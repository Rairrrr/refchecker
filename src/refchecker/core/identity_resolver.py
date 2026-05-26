"""
core/identity_resolver.py — local deterministic identity resolution.

Per the "Step 1.5" plan: external search APIs (Semantic Scholar, CrossRef,
OpenAlex, DBLP, ACL Anthology) are demoted to RECALL — they return top-k
candidates only. This module is the sole IDENTITY arbiter: given a cited
reference and a candidate paper, decide whether the candidate truly
represents the citation.

Rejection semantics (critical):
- Rejection means "this candidate is not the cited paper" — the caller
  should fall back to the next candidate or the next checker.
- Rejection does NOT mean "the citation is fabricated". That's a separate
  downstream decision made only when *no* candidate from *any* source
  passes acceptance.

Rule precedence (intentional):
- Rules are evaluated top-to-bottom; the first rule that triggers ends
  the decision. Rule 2 (first-author mismatch + 0 author overlap) fires
  BEFORE Rule 4 (short-title supporting evidence). This means venue / year
  alone CANNOT rescue a candidate whose first author is completely
  different from the cited one. Rationale: short-title coincidences with
  venue or year (e.g. "GAN" at NIPS 2014) are common in academic data
  and would otherwise produce more false accepts than false rejects.
  Rule 4's escape clauses (matching year / venue) only apply when at
  least one cited author overlaps the candidate's author list.

Public surface:
- ``IdentityResolver``         — canonical class-based orchestrator. Owns
  thresholds and an optional decision-log callback for observability.
  Prefer this in new code; supports test injection via
  ``set_default_resolver`` / ``using_resolver``.
- ``is_acceptable_candidate``  — module-level shim that delegates to the
  default ``IdentityResolver`` instance. Kept for backward compatibility
  so existing imports keep working without touching every callsite. Any
  observability hook installed on the default resolver fires here too.
- ``get_default_resolver`` / ``set_default_resolver`` / ``using_resolver``
                               — test/observability seams. Default usage
  never needs them.
"""

import logging
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple, Union

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Decision:
    """Acceptance decision for a single candidate.

    Attributes:
        accepted: True if this candidate represents the cited paper.
        score:    Composite score (kept for debugging / sorting upstream).
        reasons:  Human-readable explanations. Always populated; useful
                  for tests and debugging.
    """
    accepted: bool
    score: float
    reasons: List[str]


# Default tunable thresholds — change via regression tests, not by intuition.
# Exposed as module constants so callers can read the default; the
# ``IdentityResolver`` class accepts overrides for these values.
_TITLE_HARD_FLOOR = 0.70  # Below this RapidFuzz ratio, not the same paper.
_SHORT_TITLE_WORDS = 4  # ≤ 4 content words = "short title" needing extra evidence.
_CONTAINMENT_LENGTH_RATIO = 1.5  # Candidate must be ≤ 1.5× cited length to escape Rule 3.


# ─────────────── Helpers ───────────────

_STOPWORDS = {
    'a', 'an', 'the', 'of', 'for', 'with', 'and', 'or', 'on', 'in',
    'to', 'is', 'are', 'by', 'from', 'as',
}


def _content_words(title: str) -> List[str]:
    """Return the content (non-stopword) words of a normalized title."""
    from refchecker.utils.text_utils import normalize_paper_title
    norm = normalize_paper_title(title or '')
    return [w for w in norm.split() if w and w not in _STOPWORDS]


def _first_author_name(authors: List[Any]) -> Optional[str]:
    """Extract the first author's display name from a mixed list (strings
    and/or dicts as returned by S2/Crossref/OpenAlex)."""
    if not authors:
        return None
    first = authors[0]
    if isinstance(first, dict):
        return first.get('name') or first.get('display_name')
    return str(first).strip() if first else None


def _author_overlap(cited: List[Any], candidate: List[Any]) -> float:
    """Fraction of cited authors with ≥1 matching name in the candidate list.

    Uses ``enhanced_name_match`` for tolerance to formats like
    "Goodfellow, Ian" ↔ "I. Goodfellow".
    """
    from refchecker.utils.text_utils import enhanced_name_match
    if not cited or not candidate:
        return 0.0
    cand_names = [
        (a.get('name') if isinstance(a, dict) else str(a)) for a in candidate
    ]
    cand_names = [n for n in cand_names if n]
    if not cand_names:
        return 0.0
    matches = 0
    for c in cited:
        c_name = c.get('name') if isinstance(c, dict) else str(c)
        if not c_name:
            continue
        for cand_name in cand_names:
            if enhanced_name_match(c_name, cand_name):
                matches += 1
                break
    return matches / len(cited)


def _normalize_id(value: Any) -> str:
    """Lowercase + strip for ID comparison (DOI, arXiv ID)."""
    if value is None:
        return ''
    return str(value).strip().lower()


def _venue_overlap(cited_venue: str, candidate_venue: Any) -> bool:
    """Loose venue match: either string contains the other after lowercasing.

    Handles dict-valued venue fields from OpenAlex (``{'name': ...}``).
    """
    if isinstance(candidate_venue, dict):
        candidate_venue = candidate_venue.get('name') or ''
    cv = (cited_venue or '').strip().lower()
    nv = (candidate_venue or '').strip().lower()
    if not cv or not nv:
        return False
    return cv in nv or nv in cv


def _title_ratio(cited_title: str, candidate_title: str) -> float:
    """RapidFuzz ratio in [0, 1] on normalized titles."""
    from refchecker.utils.text_utils import calculate_title_similarity
    return calculate_title_similarity(cited_title or '', candidate_title or '')


# ─────────────── Core decision function ───────────────


def _evaluate_candidate(
    cited_ref: Dict[str, Any],
    candidate: Dict[str, Any],
    base_score: float,
    title_hard_floor: float,
    short_title_words: int,
    containment_length_ratio: float,
) -> Decision:
    """Core acceptance logic (used by both the module-level helper and the
    ``IdentityResolver`` class). Thresholds are passed in explicitly so the
    class can override them without mutating module state.
    """
    from refchecker.utils.text_utils import enhanced_name_match

    reasons: List[str] = []

    cited_title = (cited_ref.get('title') or '').strip()
    candidate_title = (
        candidate.get('title') or candidate.get('display_name') or ''
    ).strip()

    cited_authors = cited_ref.get('authors') or []
    candidate_authors = candidate.get('authors') or []
    cited_first = _first_author_name(cited_authors)
    candidate_first = _first_author_name(candidate_authors)

    cited_doi = _normalize_id(cited_ref.get('doi'))
    cited_arxiv = _normalize_id(cited_ref.get('arxiv_id'))
    candidate_ext = candidate.get('externalIds') or candidate.get('external_ids') or {}
    if not isinstance(candidate_ext, dict):
        candidate_ext = {}
    candidate_doi = _normalize_id(candidate_ext.get('DOI') or candidate_ext.get('doi'))
    candidate_arxiv = _normalize_id(candidate_ext.get('ArXiv') or candidate_ext.get('arxiv'))

    # ── Short-circuit: identical strong identifier ──
    if cited_doi and candidate_doi and cited_doi == candidate_doi:
        reasons.append('accept: DOI exact match')
        return Decision(True, max(base_score, 1.5), reasons)
    if cited_arxiv and candidate_arxiv and cited_arxiv == candidate_arxiv:
        reasons.append('accept: arXiv ID exact match')
        return Decision(True, max(base_score, 1.5), reasons)

    # Pre-compute signals shared by Rules 2–4.
    title_ratio = _title_ratio(cited_title, candidate_title)
    first_author_matches = bool(
        cited_first and candidate_first
        and enhanced_name_match(cited_first, candidate_first)
    )

    # ── Rule 1: title similarity hard floor ──
    if title_ratio < title_hard_floor:
        reasons.append(
            f'reject (rule 1): title similarity {title_ratio:.2f} < '
            f'floor {title_hard_floor:.2f}'
        )
        return Decision(False, base_score, reasons)

    # ── Rule 2: first-author mismatch + 0 author overlap ──
    if cited_first and candidate_first and not first_author_matches:
        overlap = _author_overlap(cited_authors, candidate_authors)
        if overlap == 0.0:
            reasons.append(
                f'reject (rule 2): first author "{cited_first}" != '
                f'"{candidate_first}" and 0 author overlap — different paper'
            )
            return Decision(False, base_score, reasons)

    # ── Rule 3: containment with length penalty ──
    cited_norm = cited_title.lower().strip()
    cand_norm = candidate_title.lower().strip()
    if (
        cited_norm
        and cand_norm
        and cited_norm != cand_norm
        and cited_norm in cand_norm
        and len(cand_norm) > containment_length_ratio * len(cited_norm)
    ):
        # Escape clause: strong first-author match OR DOI/arXiv match (handled
        # earlier as short-circuit; if we get here, no strong-ID match exists).
        if not first_author_matches:
            reasons.append(
                f'reject (rule 3): cited title is substring of much longer '
                f'candidate title ({len(cand_norm)} chars vs {len(cited_norm)}) '
                f'and no strong-author/ID anchor — likely a different paper '
                f'that merely references the cited work'
            )
            return Decision(False, base_score, reasons)

    # ── Rule 4: short title needs supporting evidence ──
    word_count = len(_content_words(cited_title))
    if word_count <= short_title_words:
        signals: List[str] = []
        if first_author_matches:
            signals.append('first-author')
        cited_year = cited_ref.get('year')
        candidate_year = candidate.get('year') or candidate.get('publication_year')
        if cited_year and candidate_year:
            try:
                if abs(int(cited_year) - int(candidate_year)) <= 1:
                    signals.append('year')
            except (TypeError, ValueError):
                pass
        cited_venue = (cited_ref.get('venue') or cited_ref.get('journal') or '')
        candidate_venue = (
            candidate.get('venue')
            or candidate.get('publicationVenue')
            or candidate.get('journal')
            or ''
        )
        if _venue_overlap(cited_venue, candidate_venue):
            signals.append('venue')

        if not signals:
            reasons.append(
                f'reject (rule 4): short title ({word_count} content words) '
                f'with no supporting evidence (first-author / year / venue '
                f'all unmatched)'
            )
            return Decision(False, base_score, reasons)

    reasons.append(
        f'accept: title_ratio={title_ratio:.2f}, '
        f'first_author_match={first_author_matches}, '
        f'content_words={word_count}'
    )
    return Decision(True, base_score, reasons)


# ─────────────── Module-level helper (backward compatible) ───────────────


def is_acceptable_candidate(
    cited_ref: Dict[str, Any],
    candidate: Dict[str, Any],
    base_score: float = 0.0,
) -> Decision:
    """Decide whether ``candidate`` represents the paper described by ``cited_ref``.

    Pre-check: identical DOI or arXiv ID is a definitive accept (short-circuit).

    Otherwise applies four hard-reject rules from Codex's Step 1.5 plan:

      Rule 1  — Title similarity below ``_TITLE_HARD_FLOOR`` → reject.
      Rule 2  — Both sides have a named first author, they don't match,
                and overall author overlap is 0 → reject.
      Rule 3  — Cited title is a strict substring of candidate title AND
                candidate is > 1.5× longer → reject UNLESS DOI/arXiv ID
                matches or the first author strongly matches.
      Rule 4  — Short cited title (≤ 4 content words) must have at least
                one supporting signal: first-author match, year-within-1,
                or venue overlap → reject otherwise.

    This is the backward-compatible shim. Internally it delegates to the
    module-level default ``IdentityResolver`` instance, so any observability
    hook installed via ``set_default_resolver`` fires for both code paths.
    New code that needs to pick among several candidates should call
    ``IdentityResolver.resolve`` directly.

    Returns:
        Decision(accepted, score, reasons). ``reasons`` always contains
        at least one entry explaining the verdict.
    """
    return _default_resolver.evaluate(cited_ref, candidate, base_score=base_score)


# ─────────────── Class-based orchestrator ───────────────


# A candidate may arrive as:
#   - a raw dict (the resolver will use ``base_score=0.0``), OR
#   - a (score, dict) tuple from upstream scoring (e.g. find_best_match).
# Both shapes are accepted by ``IdentityResolver.resolve`` to keep the API
# friction-free for the various checkers that already compute their own
# similarity scores.
CandidateInput = Union[Dict[str, Any], Tuple[float, Dict[str, Any]]]


class IdentityResolver:
    """Stateless orchestrator that picks the best accepted candidate.

    Wraps ``_evaluate_candidate`` with multi-candidate logic: given a
    list of candidates (in any order), it evaluates each one against the
    same acceptance rules and returns the first accepted candidate when
    sorted by score (descending).

    Configuration is set once at construction time and never mutated;
    calling ``resolve`` repeatedly on the same instance must always give
    the same answer for the same inputs (statelessness contract — see
    ``tests/unit/test_identity_resolver.py``).

    Args:
        title_hard_floor:        Override for ``_TITLE_HARD_FLOOR``.
        short_title_words:       Override for ``_SHORT_TITLE_WORDS``.
        containment_length_ratio: Override for ``_CONTAINMENT_LENGTH_RATIO``.
        decision_log:            Optional callback fired after every
                                 ``evaluate`` call with
                                 ``(cited_ref, candidate, decision)``.
                                 Exceptions inside the callback are
                                 swallowed so observability can never
                                 crash verification. Use for metrics /
                                 debug logging / test spies.

    All defaults match the module-level constants so the class behaves
    identically to ``is_acceptable_candidate`` when no overrides are
    passed in.
    """

    def __init__(
        self,
        title_hard_floor: float = _TITLE_HARD_FLOOR,
        short_title_words: int = _SHORT_TITLE_WORDS,
        containment_length_ratio: float = _CONTAINMENT_LENGTH_RATIO,
        decision_log: Optional[
            Callable[[Dict[str, Any], Dict[str, Any], Decision], None]
        ] = None,
    ) -> None:
        self.title_hard_floor = title_hard_floor
        self.short_title_words = short_title_words
        self.containment_length_ratio = containment_length_ratio
        self._decision_log = decision_log

    def evaluate(
        self,
        cited_ref: Dict[str, Any],
        candidate: Dict[str, Any],
        base_score: float = 0.0,
    ) -> Decision:
        """Evaluate a single candidate using this resolver's thresholds.

        Equivalent to ``is_acceptable_candidate`` but with class-configured
        thresholds applied. Useful when a caller already picked the
        candidate and only needs a yes/no decision.
        """
        decision = _evaluate_candidate(
            cited_ref,
            candidate,
            base_score=base_score,
            title_hard_floor=self.title_hard_floor,
            short_title_words=self.short_title_words,
            containment_length_ratio=self.containment_length_ratio,
        )
        if self._decision_log is not None:
            try:
                self._decision_log(cited_ref, candidate, decision)
            except Exception:
                # Observability must never crash the verification path.
                pass
        return decision

    def resolve(
        self,
        cited_ref: Dict[str, Any],
        candidates: Sequence[CandidateInput],
    ) -> Optional[Tuple[Dict[str, Any], Decision]]:
        """Pick the best accepted candidate from a list.

        Iterates the candidates sorted by score (descending — pre-scored
        tuples use their score; bare dicts default to 0.0) and returns
        the first one that passes the acceptance rules along with its
        decision. Returns ``None`` if no candidate is acceptable, which
        the caller should treat as "this source has nothing to offer —
        try the next checker", NOT as "the citation is fabricated".

        Args:
            cited_ref:  The cited reference dict (must contain at least
                        ``title``; may also contain ``authors``, ``year``,
                        ``venue``, ``doi``, ``arxiv_id``).
            candidates: Either a list of candidate dicts, or a list of
                        ``(score, candidate_dict)`` tuples from upstream
                        scoring. The two shapes can be mixed in the same
                        list — bare dicts are treated as score=0.0.

        Returns:
            ``(candidate_dict, decision)`` for the best accepted
            candidate, or ``None`` if every candidate was rejected.
        """
        if not candidates:
            return None

        # Normalize to ``(score, candidate)`` pairs.
        scored: List[Tuple[float, Dict[str, Any]]] = []
        for entry in candidates:
            if isinstance(entry, tuple) and len(entry) == 2:
                score, candidate = entry
                try:
                    score_f = float(score)
                except (TypeError, ValueError):
                    score_f = 0.0
                scored.append((score_f, candidate))
            elif isinstance(entry, dict):
                scored.append((0.0, entry))
            else:
                # F-09: Skip malformed entries — we don't want a single
                # bad row from an upstream API to derail the whole resolve
                # — but log it so schema drift in upstream responses is
                # visible at DEBUG level.
                logger.debug(
                    "identity_resolver.resolve: skipping malformed entry "
                    f"(type={type(entry).__name__})"
                )

        if not scored:
            return None

        # Highest score first; stable secondary sort by title so equal-score
        # ties resolve deterministically (matches find_best_match's contract).
        scored.sort(key=lambda x: (-x[0], (x[1].get('title') or x[1].get('display_name') or '')))

        for score, candidate in scored:
            decision = self.evaluate(cited_ref, candidate, base_score=score)
            if decision.accepted:
                # Carry the input score through unchanged in the returned
                # decision (the helper may have bumped it for strong-ID
                # matches; preserve that behavior).
                return candidate, decision

        return None


# ─────────────── Default-resolver injection seam ───────────────


# Module-level default instance shared by the ``is_acceptable_candidate``
# shim and any caller that explicitly opts in via ``get_default_resolver``.
# Mutated via ``set_default_resolver`` / ``using_resolver`` so test code
# can install spies/mocks for both entry points in one place.
_default_resolver: "IdentityResolver" = IdentityResolver()


def get_default_resolver() -> "IdentityResolver":
    """Return the current module-default ``IdentityResolver`` instance.

    Production code typically does not need to call this — the shim
    ``is_acceptable_candidate`` and the class ``IdentityResolver()`` are
    both fine. Use this when you want to install an observability hook
    once and have both entry points pick it up.
    """
    return _default_resolver


def set_default_resolver(resolver: "IdentityResolver") -> "IdentityResolver":
    """Replace the module default with ``resolver`` and return the previous one.

    The return value lets tests save/restore the previous default
    explicitly. For block-scoped temporary replacement prefer
    ``using_resolver`` instead — it can't leak on assertion failures.
    """
    global _default_resolver
    previous = _default_resolver
    _default_resolver = resolver
    return previous


@contextmanager
def using_resolver(resolver: "IdentityResolver") -> Iterator["IdentityResolver"]:
    """Context manager that temporarily installs ``resolver`` as the default.

    On exit (including via exception) the previous default is restored.
    Intended for tests that want both ``is_acceptable_candidate`` and
    direct ``IdentityResolver()`` usage to see a configured spy.
    """
    previous = set_default_resolver(resolver)
    try:
        yield resolver
    finally:
        set_default_resolver(previous)

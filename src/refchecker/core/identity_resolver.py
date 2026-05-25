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

Currently exposes ``is_acceptable_candidate``. Step 2 will extend this
module to a full resolver class that orchestrates candidate collection
across providers.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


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


# Tunable thresholds — change via regression tests, not by intuition.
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


# ─────────────── Main entry point ───────────────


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

    Returns:
        Decision(accepted, score, reasons). ``reasons`` always contains
        at least one entry explaining the verdict.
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
    if title_ratio < _TITLE_HARD_FLOOR:
        reasons.append(
            f'reject (rule 1): title similarity {title_ratio:.2f} < '
            f'floor {_TITLE_HARD_FLOOR:.2f}'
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
        and len(cand_norm) > _CONTAINMENT_LENGTH_RATIO * len(cited_norm)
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
    if word_count <= _SHORT_TITLE_WORDS:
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

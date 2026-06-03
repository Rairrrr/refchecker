"""Natural-prose reference list parser (APA / NeurIPS / ICML style).

Many CS papers — especially conference submissions like NeurIPS, ICML,
ICLR, ACL — use a "natural prose" reference list with no numbered
bracket prefix. Each entry looks like:

    Carlos E. Jimenez, John Yang, Alexander Wettig, Shunyu Yao,
    Kexin Pei, Ofir Press, and Karthik R. Narasimhan. SWE-bench: Can
    language models resolve real-world github issues? In The Twelfth
    International Conference on Learning Representations, 2024. URL
    https://openreview.net/forum?id=VTF8yNQM66.

with the structure roughly:
    <Authors>. <Title>. <Venue/Container>, <Year>. [URL/DOI] [extras].

The fork's two existing parsers don't handle this:
  * BibTeX parser needs ``@article{}`` envelopes
  * GB/T 7714 parser needs ``[1]`` numbering + ``[J]/[C]`` type markers

Without a parser for this format, no-LLM PDF uploads of NeurIPS-style
drafts can't extract any references at all — the user sees a
"GROBID/LLM unavailable" error even though the REFERENCES section was
sliced successfully. This module closes that gap.

We deliberately keep the parser conservative: it produces ``raw_text +
title + authors + year + url`` for each entry and lets the verifier do
the rest (title-based Semantic Scholar lookup is the workhorse). We do
NOT try to parse venue/journal/booktitle perfectly — that's a separate
problem space and the existing matching pipeline is robust to noisy
venues when the title is right.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List


__all__ = [
    "is_natural_prose_format",
    "parse_natural_prose_references",
    "preprocess_pdf_noise",
]


# ─────────────────────────  Preprocessing  ─────────────────────────


# NeurIPS / ICML drafts often have inline line numbers at the END of
# every visual line: ``Anthropic. Equipping ... Anthropic En- 387``.
# Strip them BEFORE any other processing so the wrap-joining and
# entry-splitting heuristics aren't fooled by stray digits. We only
# match 1-4 digits to avoid eating real numbers in titles like
# "10.1145/...". The trailing whitespace constraint keeps page-numbers
# inside text unaffected.
_LINE_NUMBER_RE = re.compile(r"[ \t]+\d{1,4}[ \t]*$", flags=re.MULTILINE)

# PDF text extraction often wraps URLs across visual lines, inserting a
# newline mid-URL. Two real shapes from the SkillTestBench fixture:
#   ``https://www.ndss-symposium.\norg/papers/...``  (split at domain dot)
#   ``https://...com/engineering/\nequipping-agents-...`` (split after path slash,
#                                                          line number already
#                                                          stripped above)
# We only rejoin when the URL ends in a "joint" character — one of
# ``[./?=&_-]`` — AND the next line starts with a URL-like token
# (lowercase letter, digit, or URL punctuation). This conservative
# pattern preserves the negative case ``URL https://x.com.\nJones K. ...``
# where the URL legitimately terminates and a new entry begins.
_URL_LINE_BREAK_RE = re.compile(
    r"(https?://\S+[./?=&_\-])"
    r"\s*\n[ \t]*"
    r"(?=[a-z0-9/?=&%#~+\-])"
)

# PDFs typically hyphenate words at line wraps: ``En-\ngineering``. Join
# them back BEFORE flattening line breaks so we don't end up with
# ``En- gineering``.
_HYPHEN_WRAP_RE = re.compile(r"-\s*\n\s*")

# Running header / footer detection. Publisher PDFs repeat a header or footer
# on every page — e.g. ``W. Wu et al.`` (first-author running header) or
# ``Expert Systems With Applications 284 (2025) 127823`` (journal-volume
# footer). When the reference section spans pages these land BETWEEN entries
# and the entry-splitter mistakes the header for a new author line, spawning
# ghost entries and corrupting the entries on either side of the page break.
# We strip any short line that recurs >= this many times — a real reference
# line essentially never repeats verbatim, while a running header repeats
# once per page.
_RUNNING_HEADER_MIN_REPEATS = 4
_RUNNING_HEADER_MAX_LEN = 130
# Leading / trailing bare page numbers vary per page, so normalise them away
# before grouping (``5826 IEEE TRANS…`` and ``5827 IEEE TRANS…`` are the same
# running header).
_LEADING_PAGENO_RE = re.compile(r"^\d{1,4}\s+")
_TRAILING_PAGENO_RE = re.compile(r"\s+\d{1,4}$")


def _running_header_key(line: str) -> str:
    """Normalised form of a line for running-header frequency grouping."""
    s = re.sub(r"\s+", " ", line).strip()
    s = _LEADING_PAGENO_RE.sub("", s)
    s = _TRAILING_PAGENO_RE.sub("", s)
    return s


def _strip_running_headers(text: str) -> str:
    """Remove repeated page headers / footers from a bibliography block.

    Conservative by construction: only lines whose normalised form recurs
    >= ``_RUNNING_HEADER_MIN_REPEATS`` times AND are at most
    ``_RUNNING_HEADER_MAX_LEN`` chars are dropped. Real reference entries are
    long and unique, so they never trip the threshold; running headers are
    short and recur once per page. A coincidentally repeated short venue line
    would at worst lose its standalone copies (title-based matching still
    works), never a whole reference.
    """
    lines = text.split("\n")
    counts: Counter = Counter()
    for line in lines:
        key = _running_header_key(line)
        if key:
            counts[key] += 1
    repeated = {
        key
        for key, count in counts.items()
        if count >= _RUNNING_HEADER_MIN_REPEATS and 3 <= len(key) <= _RUNNING_HEADER_MAX_LEN
    }
    if not repeated:
        return text
    kept = [line for line in lines if _running_header_key(line) not in repeated]
    return "\n".join(kept)

# PDF extraction can drop the space between a title-final period and the
# container title: ``agents.Transactions on Machine Learning Research``.
# Repair only the sentence-like shape (lowercase/digit + period + Titlecase)
# so URLs and initials are not flattened indiscriminately.
_MISSING_SENTENCE_SPACE_RE = re.compile(r"(?<=[a-z0-9])\.(?=[A-Z][a-z])")

# Natural-prose references often write ``Title. In Venue, 2024``. When PDF
# extraction drops the space after "In" we get ``InNetwork ...`` / ``InThe``.
# The verifier should compare the venue itself, not the leading preposition.
_LEADING_IN_VENUE_RE = re.compile(r"^In(?::|\s+|(?=[A-Z]))\s*")


def preprocess_pdf_noise(text: str) -> str:
    """Strip PDF text-extraction artifacts before any parser sees the text.

    Three artifacts are normalised in order:

      1. **End-of-line line numbers** — NeurIPS / ICML drafts have inline
         line numbers at the end of every visual line. Strip BEFORE URL
         rejoin so that line numbers can't sit between a URL fragment
         and its continuation.
      2. **URL line-wrap rejoin** — when a URL is broken across visual
         lines (``...symposium.\norg/...``), rejoin it. Conservative —
         only fires when the URL ends in a joint character AND the
         continuation looks URL-like (no Capital letter, no English
         continuation words).
      3. **Hyphenated word wraps** — ``com-\nputer`` → ``computer``.

    Critically, this does NOT flatten arbitrary newlines — the
    entry-merging logic in ``_split_entries`` relies on line boundaries
    to identify where one entry ends and the next begins. Flattening
    early was the bug that limited the original implementation to 5
    entries on a 14-ref NeurIPS draft: the URL noise between year-period
    and the next entry's name made the year-anchored regex split fail.

    Public symbol — also called from ``core.refchecker.parse_references``
    on PDF-extracted bibliography text before LLM extraction, so the
    LLM sees clean input rather than line-numbered / wrapped fragments.
    """
    if not text:
        return ""
    text = _LINE_NUMBER_RE.sub("", text)
    # Strip repeated page headers/footers BEFORE URL rejoin and entry
    # splitting so they can't be mistaken for new author lines (ghost
    # entries) — see ``_strip_running_headers``.
    text = _strip_running_headers(text)
    text = _URL_LINE_BREAK_RE.sub(r"\1", text)
    text = _HYPHEN_WRAP_RE.sub("", text)
    text = _MISSING_SENTENCE_SPACE_RE.sub(". ", text)
    return text.strip()


# Backwards-compatible alias for the private name used by the internal
# parser pipeline before the public rename. Kept as a thin alias rather
# than a duplicate function so future changes touch one place.
_preprocess = preprocess_pdf_noise


# ─────────────────────────  Detection  ─────────────────────────


# Heuristic year — anchored on word boundaries.
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")

# Negative signal: the format-specific parsers should win on their own
# input. If we see any of these, decline and let the dedicated parser
# upstream handle it.
_BIBTEX_ENTRY_RE = re.compile(r"@\s*\w+\s*\{", flags=re.I)
_BIBITEM_RE = re.compile(r"\\bibitem\b|\\begin\{thebibliography\}")
_GBT7714_HEAD_RE = re.compile(r"^\s*\[\d+\]\s", flags=re.M)


def is_natural_prose_format(text: str) -> bool:
    """Return True when ``text`` looks like a natural-prose ref list.

    The check is deliberately permissive — we only want to ROUTE
    correctly. Final correctness is enforced by the parser: if it
    extracts zero entries, the wrapper falls through to its other
    fallbacks.

    Positive signals (all required):
      * at least 2 four-digit years anywhere in the text (a one-ref
        block isn't worth the false-positive risk against single
        paragraphs containing a year)
      * NOT BibTeX (no ``@article{}`` envelopes)
      * NOT \\bibitem / thebibliography
      * NOT GB/T 7714 (no ``[N]`` numbered line opener)
    """
    if not text or not text.strip():
        return False
    if _BIBTEX_ENTRY_RE.search(text):
        return False
    if _BIBITEM_RE.search(text):
        return False
    if _GBT7714_HEAD_RE.search(text):
        return False
    if len(_YEAR_RE.findall(text)) < 2:
        return False
    return True


# ─────────────────────────  Entry splitting  ─────────────────────────


# Standalone page-number line: just digits (with optional whitespace).
# In NeurIPS / ICML drafts the bib section is interrupted by page-number
# lines like ``12\n`` or ``\t13\t\n``. These must be dropped when
# merging multi-line entries, otherwise the digit gets attached to the
# previous entry's tail and confuses field extraction.
_PAGE_NUMBER_LINE_RE = re.compile(r"^\s*\d{1,3}\s*$")

# Author/org name pattern that signals the START of a new entry. Four
# accepted shapes, matched at the beginning of a stripped line:
#
#   1. ``Capital lowercase+ (Capital lowercase*)*\, ...`` or
#      ``Capital lowercase+ (Capital lowercase*)*\s+[A-Z]\.`` —
#      Covers both ``Patrick Lewis, Ethan ...`` and ``Carlos E. Jimenez, ...``
#      The follow-up MUST be either a comma OR a middle-initial token; this
#      rejects continuation lines like ``Statistical Mechanics and its
#      Applications`` whose Capital-lowercase prefix would otherwise pass.
#   2. ``F. M. Last, ...`` —
#      ``F. F. Xu, Yufan ...``          (Initials-first style)
#   3. ``Organisation. Capital`` —
#      ``Anthropic. Equipping ...``     (single-token org + period + Capital)
#
# We deliberately keep the pattern conservative — false negatives
# (treating a real entry-start as a continuation) lose at most one
# entry, while false positives (splitting mid-entry) corrupt fields.
_ENTRY_START_RE = re.compile(
    r"^"
    r"(?:"
    # FirstName LastName, ... | FirstName M. Last | Lastname, I. | Other Author. Title
    # Name token: ``[A-Z][a-zA-Z']+`` allows internal caps (``McDonald``,
    # ``MacBook``) and apostrophes (``O'Neil``). The trailing alternation
    # rejects "Statistical Mechanics and ..." — a Capital-lowercase prefix
    # that doesn't end with one of:
    #   ``,``         (comma after surname: ``Lewis,``)
    #   ``\s+[A-Z]\.``(middle initial: ``Carlos E.``)
    #   ``\.\s+[A-Z]``(end-of-name period + title-start: ``Other Author. T``)
    # The "ends with space + lowercase" pattern of continuation lines
    # (``Statistical Mechanics and ...``) is not matched by any of these.
    # Known limitations (future work):
    #   - lowercase particles ``van der`` / ``de la`` need a prefix relaxation
    #   - non-ASCII letters ``García`` / ``Žižek`` need Unicode-aware classes
    #   - two-author ``A and B. Title`` (no comma) merges with previous entry
    r"[A-Z][a-zA-Z']+(?:[ \-][A-Z][a-zA-Z']*)*(?:,|\s+[A-Z]\.|\.\s+[A-Z])"
    r"|"
    # F. M. Last, ...
    r"[A-Z]\.\s*[A-Z]?\.?\s+[A-Z][a-z]+"
    r"|"
    # Organisation. or Anthropic.
    r"[A-Z][A-Za-z\-]*\.\s+[A-Z]"
    r")"
)

# Words that, when starting a line, strongly suggest the line is a
# continuation of the previous entry (not a new entry's start). Examples
# from real PDFs: ``and Karthik R. Narasimhan. SWE-bench`` ← the "and"
# starts a continuation of the author list.
_CONTINUATION_PREFIXES = (
    "and ", "et ", "or ", "with ", "via ", "in ", "from ",
    "the ", "an ", "a ", "to ", "on ", "of ", "for ", "by ",
    # PDF extraction artifacts at line start
    "https://", "http://", "URL ", "doi:", "pp.", "pages ",
    "vol.", "volume ", "no.", "number ",
)


# Venue / journal continuation lines that masquerade as an author list
# because they open with capitalised words + comma — e.g.
# ``Physical Review E, 102(4), Article 042303.`` or ``Journal of X, 15,
# 21-39.``. They carry a volume / issue / article / page tail and (crucially)
# NO publication year. If such a line is mistaken for an entry start it
# flushes the real entry early AND, having no year of its own, swallows the
# NEXT real entry (the ``Physical Review E … Gao, L. …`` merge bug). Reject
# them so they stay attached to their own reference.
_VENUE_CONTINUATION_RE = re.compile(
    r"^[A-Z][A-Za-z.&'\- ]+,\s*"
    r"(?:\d{1,4}(?:\(\d+[A-Za-z]?\))?|Vol\.?\b|Article\b|pp\.?\b|p\.\s)"
)

# ``Word, <digit | lowercase | volume/page keyword>`` is a venue / edition
# continuation (``Springer, 2019.``, ``Nature, 512``, ``Elsevier, pp. 1-23``),
# NOT a new entry. We deliberately do NOT reject ``Word, Capitalised`` because
# that may be a real surname-first name with a spelled-out given name
# (``Wang, Lihua`` — romanised Chinese), which earlier over-rejection dropped.
_VENUE_OR_EDITION_TAIL_RE = re.compile(
    r"^[A-Z][A-Za-z'\-]+,\s+"
    r"(?:\d|[a-z]|Vol\b|pp\b|p\.\s|No\.|Article\b|Proceedings\b|Springer\b|Elsevier\b)"
)


def _looks_like_entry_start(line: str) -> bool:
    """Return True when ``line`` begins a new bibliography entry.

    Conservative — prefers false negatives (under-split) to false
    positives (mid-entry split). The accepted shapes are documented in
    ``_ENTRY_START_RE``.
    """
    stripped = line.lstrip()
    if not stripped or len(stripped) < 5:
        return False
    # First-char must be uppercase ASCII (orgs and Western names start
    # with one — we'll add CJK support as a separate parser later).
    if not stripped[0].isupper():
        return False
    lowered = stripped.lower()
    if any(lowered.startswith(p.lower()) for p in _CONTINUATION_PREFIXES):
        return False
    # Year-less venue continuation with a volume/article/page tail.
    if not _YEAR_RE.search(stripped) and _VENUE_CONTINUATION_RE.match(stripped):
        return False
    # Single-word + comma + (digit / lowercase / venue keyword) continuation.
    if _VENUE_OR_EDITION_TAIL_RE.match(stripped):
        return False
    return bool(_ENTRY_START_RE.match(stripped))


def _split_entries(text: str) -> List[str]:
    """Split a preprocessed bibliography into individual entry strings.

    Strategy: scan line-by-line. The FIRST line that looks like a name
    starts the first entry; subsequent lines either continue the
    current entry (default) or open a new one (when they match an
    entry-start name pattern AND the previous entry already contains a
    year — i.e. it's "finished enough" to close).

    Returns a list of single-line strings (we join the multi-line
    continuations back with spaces, with hyphenated wraps already
    repaired by ``_preprocess``).
    """
    entries: List[str] = []
    current: List[str] = []
    current_has_year = False

    def _flush() -> None:
        nonlocal current, current_has_year
        if not current:
            return
        merged = " ".join(part.strip() for part in current if part.strip())
        merged = re.sub(r"\s+", " ", merged).strip()
        if merged and len(merged) >= 30:
            entries.append(merged)
        current = []
        current_has_year = False

    for raw_line in text.split("\n"):
        line = raw_line.rstrip()
        # Drop standalone page-number lines.
        if _PAGE_NUMBER_LINE_RE.match(line):
            continue
        if not line.strip():
            continue

        if current and current_has_year and _looks_like_entry_start(line):
            _flush()

        current.append(line)
        if not current_has_year and _YEAR_RE.search(line):
            current_has_year = True

    _flush()
    return entries


# ─────────────────────────  Per-entry field extraction  ─────────────────────────


# URL — capture http/https URLs (DOI URLs too); trim trailing punctuation.
_URL_RE = re.compile(r"https?://\S+")

# DOI — bare form 10.<registrant>/<suffix>. Same shape as gbt7714_parser.
_DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s,]+")

# Author/title boundary: a period+space followed by a Capital letter
# starting the title. The three branches handle the three common shapes:
#
#   Branch 1 — 2+ lowercase + period + Capital. Catches ordinary
#              sentence boundaries like "world. The next sentence".
#   Branch 2 — Question mark + Capital. Title ending in a question.
#   Branch 3 — Author initial (single Capital after a space) + period
#              + Capital + 2+ lowercase. Catches the canonical academic
#              "Lastname I. Title goes here" pattern, e.g.
#              ``Parmar N. Attention is all you need``. WITHOUT this
#              branch, the boundary detector falls all the way through
#              to the next real sentence inside the title and treats the
#              first half of the title as more authors.
# Title-start character classes, shared by the boundary branches below.
# ``[^\W_]`` is a Unicode letter/digit minus underscore — it covers ASCII
# letters/digits AND non-ASCII title starts ("τ-bench" Greek, accented
# letters, CJK) and digit starts ("5G networks for ..."). Quotes are added
# explicitly. The *initial* variant additionally EXCLUDES ASCII capitals so
# the single-initial branches can't fire on an author-list continuation like
# "R. Narasimhan" (a middle initial, not a title).
_NATURAL_TITLE_START = r"(?:[^\W_]|[\"'])"
_NATURAL_INITIAL_TITLE_START = r"(?:[a-z0-9]|[^\W_\x00-\x7F]|[\"'])"

# Author/title boundary detector. Branch order matters (alternation is
# leftmost-match). The negative lookbehinds exclude common abbreviations that
# end in a period and would otherwise be mistaken for a sentence boundary.
# Lookbehinds are all fixed-width (Python re constraint); variable-width logic
# lives only in the lookaheads. See
# tests/unit/test_natural_prose_author_title_split.py and the Codex
# adversarial review (2026-05) for the over-match cases each guard addresses.
_SENTENCE_BOUNDARY_RE = re.compile(
    # Branch 1: "...word. Title" — period after >=2 lowercase. Abbreviation
    # guards: vs./cf./Fig./No./Eq. (and e.g./i.e./U.S. defensively) end in a
    # period and would mis-fire as a boundary.
    rf"(?<!\be\.g)(?<!\bi\.e)(?<!\bU\.S)(?<!\bvs)(?<!\bcf)"
    rf"(?<!\bFig)(?<!\bNo)(?<!\bEq)"
    rf"(?<=[a-z][a-z])\. (?={_NATURAL_TITLE_START})"
    r"|"
    # Branch 2: 2-letter Title-case surname as the last author ("Anjie Xu.
    # Title" — Xu/Wu/Li/Yu/Ng/He/...). Excludes 2-letter Title-case
    # abbreviations (Jr./Sr./Dr./St./Mr./Ms./No./Eq.); author initials like
    # "F." can't match [A-Z][a-z] (no following lowercase).
    rf"(?<!\bNo)(?<!\bEq)(?<!\bJr)(?<!\bSr)(?<!\bDr)(?<!\bSt)(?<!\bMr)(?<!\bMs)"
    rf"(?<=[A-Z][a-z])\. (?={_NATURAL_TITLE_START})"
    r"|"
    # Branch 3: question-mark sentence end ("...issues? In ...").
    rf"(?<=[a-z])\? (?={_NATURAL_TITLE_START})"
    r"|"
    # Branch 4: single-initial author tail "I. TitleWord words" with a
    # Capital-initial title. The negative lookaheads reject author-list
    # CONTINUATIONS — "I. Lastname,", "I. Lastname and X[ Y]", "I. Lastname
    # et al." — so a middle initial isn't treated as a boundary.
    r"(?<= [A-Z])\. (?=(?![A-Z][a-z]+,)"
    r"(?![A-Z][a-z]+\s+(?:and|&)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\.)"
    r"(?![A-Z][a-z]+\s+et\s+al\.)"
    r"[A-Z][a-z]+\s+[a-z])"
    r"|"
    # Branch 5: single-initial author tail with a NON-capital title start
    # (lowercase / digit / non-ASCII), e.g. "Parmar N. 5G networks ...".
    rf"(?<= [A-Z])\. (?={_NATURAL_INITIAL_TITLE_START})"
)

# Title/venue boundary: a period followed by venue-introducing word or
# proper noun. "In " is the strongest signal for conferences.
_TITLE_END_RE = re.compile(
    r"\.\s+(?=In\s|In:|[A-Z])"
    r"|"
    r"\?\s+(?=In\s|In:|[A-Z])",
)


# APA-style year boundaries — both year-in-parens and bare-year-after-comma.
# In Elsevier-style APA entries the author/title split happens RIGHT AFTER
# the year, NOT at a generic ``lowercase. Capital`` boundary. Without this
# the parser swallows the whole "<authors>. (YYYY). <title>" segment as
# authors and grabs the venue as the title.
#
# **Left-context constraint (critical):** the bare-year variants REQUIRE
# the year to be immediately preceded by an initial-and-period (``[A-Z]\.``).
# Without this constraint, the regex would match year-period sequences deep
# inside a title — e.g. MDPI software refs like
# ``Allaire, J.J.; ... rmarkdown ... R Package Version 2.13. 2019. Available
# online: ...`` would split at ``2019. Available`` because the head still
# looks APA. Requiring ``[A-Z]\.`` immediately before the year confines the
# match to legitimate author-tail positions:
#   ``..., I., YYYY.`` (initial+comma+year)   — Aboussalah, A., 2023.
#   ``..., I. YYYY.``  (initial+year, no comma) — & Imran, M. 2018.
#   ``(YYYY).``        (parens — strong APA signal, no left-context needed)
#
# Variants with single-letter year suffix ``(2019a)`` / ``, 2019a.`` /
# ``M. 2019a.`` are also handled — Python ``re`` requires fixed-width
# lookbehinds so we list each width as a separate pattern.
# The title-start lookahead. APA titles can begin with:
#   - Capital letter (``Adam deep learning ...``) — the common case
#   - Lowercase letter (``eHealth interventions ...``) — modern style
#   - Digit (``5G networks for ...``) — increasingly common
#   - Quote character (``"Quoted title here": A subtitle``) — rare but real
# The original ``(?=[A-Z])`` rejected the last 3 and made the parser fall
# through to the generic NeurIPS heuristic, which then mis-sliced the
# title at the next ``lowercase. Capital`` boundary inside the title body.
# Codex audit finding (test 3 in suggested regressions).
_APA_TITLE_START = r"[A-Za-z0-9\"']"


_APA_YEAR_BOUNDARIES = (
    # Parens APA: (2019). — strong signal, no left-context check needed.
    re.compile(rf"\(\d{{4}}[a-z]?\)\s*\.\s+(?={_APA_TITLE_START})"),
    # Bare year after abbreviated author list:
    # ``..., et al., 2022. Title`` / ``..., et al. 2022. Title``.
    re.compile(rf"(?<=et al\.,\s\d{{4}})\.\s+(?={_APA_TITLE_START})", re.I),
    re.compile(rf"(?<=et al\.\s\d{{4}})\.\s+(?={_APA_TITLE_START})", re.I),
    # Bare year after initial+comma: ``..., I., 2019.``
    re.compile(rf"(?<=[A-Z]\.,\s\d{{4}})\.\s+(?={_APA_TITLE_START})"),
    re.compile(rf"(?<=[A-Z]\.,\s\d{{4}}[a-z])\.\s+(?={_APA_TITLE_START})"),
    # Bare year after initial (no comma): ``..., I. 2019.``
    # Triggered by ``&`` joining the last author: ``& Imran, M. 2019.``
    re.compile(rf"(?<=[A-Z]\.\s\d{{4}})\.\s+(?={_APA_TITLE_START})"),
    re.compile(rf"(?<=[A-Z]\.\s\d{{4}}[a-z])\.\s+(?={_APA_TITLE_START})"),
    # Year-less APA — title follows the last initial directly:
    # ``McDonald, A. A McDonald paper. Venue, 2020.``
    # The lookbehind ``,\s[A-Z]\.`` (4 chars) anchors on the
    # comma-space-initial-period sequence; ``\s+`` consumes the space
    # *between* the period and the title start, but PRESERVES the
    # initial's period inside authors_text. Two negative-lookahead
    # constraints:
    #   * ``(?!\d{4})``           — defer to the year-anchored boundaries
    #                                 above when ``I.\s+YYYY`` is the real
    #                                 pattern (``& Imran, M. 2018. Domain``)
    #   * ``(?={start}[^.])``    — exclude mid-author multi-initial names
    #                                 like ``Ladani, B. T.`` where ``T`` is
    #                                 followed by ``.`` (next initial), not
    #                                 a title word
    re.compile(rf"(?<=,\s[A-Z]\.)\s+(?!\d{{4}})(?={_APA_TITLE_START}[^.])"),
)


# Entry head shape for APA-style ``Lastname, I.`` (possibly multi-word
# lastname). Used as a GATE: only when the entry visibly opens with this
# pattern do we trust the year-anchored boundaries above. NeurIPS / ICML
# entries that start with ``FirstName LastName`` don't match this and fall
# through to the generic sentence-boundary heuristic.
_APA_AUTHOR_HEAD_RE = re.compile(
    r"^[A-Z][a-zA-Z\-']+(?:\s+[A-Z][a-zA-Z\-']+)*\s*,\s+[A-Z]\."
)


# Single initials-only token: ``F.``, ``F. F.``, ``F. M.``. Used in
# ``_extract_authors`` to detect tokens that should be FOLDED back into
# the preceding surname instead of standing as separate "authors".
_INITIALS_ONLY_RE = re.compile(r"^[A-Z]\.(?:\s*[A-Z]\.)*$")


def _extract_authors(text: str) -> List[str]:
    """Split a comma/and-separated author list into individual names.

    Handles two distinct styles:
      1. **Forename-first** —  ``Carlos E. Jimenez, John Yang``. Each
         comma-separated token is a complete author name.
      2. **Surname-first / APA** —  ``Ali, F., El-Sappagh, S.``. The
         comma-separated tokens ALTERNATE between surname and initials.
         Pure-initials tokens are folded BACK into the previous surname
         to recover the original "Ali F." pairing.

    The fold is triggered by the token shape (``X.`` or ``X. Y.``) rather
    than a global format-detection pass, so mixed lists work transparently.
    """
    # Normalise "X, Y, and Z" → "X, Y, Z" and "X, Y, & Z" → "X, Y, Z"
    # (keep "et al" intact — it's a meaningful authorship marker).
    cleaned = re.sub(r"\s*,?\s+(?:and|&)\s+", ", ", text, flags=re.I)
    raw_parts = [p.strip() for p in cleaned.split(",") if p.strip()]

    out: List[str] = []
    for p in raw_parts:
        if not p:
            continue
        # APA-style: ``Last, I.`` — fold the initials back into the previous
        # surname so the verifier sees one author "Last I." instead of two
        # bogus authors "Last" and "I".
        if _INITIALS_ONLY_RE.match(p) and out:
            out[-1] = f"{out[-1]} {p}".rstrip(".")
            continue
        # Drop trailing periods on isolated initial tokens like "Smith J."
        # so the matcher's name-normaliser doesn't double-up.
        out.append(p.rstrip(".").strip())
    return [p for p in out if p]


def _extract_year(text: str) -> int | None:
    """Pick the most likely publication year (the LAST year mentioned)."""
    text_without_urls = _URL_RE.sub(" ", text or "")
    text_without_urls = _DOI_RE.sub(" ", text_without_urls)
    matches = _YEAR_RE.findall(text_without_urls)
    if not matches and text:
        matches = _YEAR_RE.findall(text)
    if not matches:
        return None
    try:
        return int(matches[-1])
    except ValueError:
        return None


def _extract_url(text: str) -> str | None:
    m = _URL_RE.search(text)
    if not m:
        return None
    return m.group(0).rstrip(".,;)\"'")


def _extract_doi(text: str) -> str | None:
    m = _DOI_RE.search(text)
    if not m:
        return None
    return m.group(0).rstrip(".,;)\"'")


def _clean_venue(rest: str) -> str:
    """Return the first venue/container segment without prose prefixes."""
    if not rest:
        return ""
    venue = rest.split(",", 1)[0].strip(" .")
    venue = _LEADING_IN_VENUE_RE.sub("", venue).strip(" .")
    return venue


_ORPHAN_CONTAINER_TERMS_RE = re.compile(
    r"\b("
    r"proceedings|conference|informetrics|fusion|journal|transactions|"
    r"system|systems|technology|technologies|engineering|software|fractals|"
    r"communication|computing"
    r")\b",
    flags=re.I,
)


def _looks_like_orphan_container_stub(authors: List[str], raw: str) -> bool:
    """Return True for short venue/container continuations split as refs."""
    if authors:
        return False
    if not raw:
        return False

    raw_without_urls = _URL_RE.sub(" ", raw)
    raw_without_urls = _DOI_RE.sub(" ", raw_without_urls)
    words = re.findall(r"[A-Za-z][A-Za-z\-]*", raw_without_urls)
    if len(words) > 10:
        return False
    if ":" in raw_without_urls:
        return False
    if (
        len(words) <= 8
        and re.match(r"^[A-Z][A-Za-z'\-]+,\s+[A-Z]\.", raw)
        and _YEAR_RE.search(raw)
    ):
        return True
    return bool(_ORPHAN_CONTAINER_TERMS_RE.search(raw))


def _split_authors_title(entry: str) -> tuple[List[str], str, str]:
    """Return (authors, title, rest_of_entry).

    Two-stage boundary detection:

      1. If the entry opens with an APA-style ``Lastname, I.`` head, prefer
         the YEAR-ANCHORED boundary (``(YYYY).`` or ``, YYYY.``). Without
         this the generic ``lowercase. Capital`` pattern lands at the
         title→venue boundary inside Elsevier entries and the verifier ends
         up searching the venue name as if it were a paper title.
      2. Otherwise (NeurIPS / ICML / ACL natural-prose), use the original
         sentence-boundary heuristic.
    """
    head_match = _APA_AUTHOR_HEAD_RE.match(entry.lstrip())

    if head_match:
        # APA path: pick the EARLIEST year-anchored boundary across the
        # three width variants (no parens / parens / suffixed-year).
        candidates = [b.search(entry) for b in _APA_YEAR_BOUNDARIES]
        candidates = [m for m in candidates if m is not None]
        if candidates:
            m = min(candidates, key=lambda x: x.start())
            authors_text = entry[: m.start()].strip()
            # The lookbehind variants don't consume the ``, YYYY`` or
            # ``. YYYY`` prefix — strip the trailing year token so it
            # doesn't leak into the author list as a fake "2023" author.
            # Use a lookbehind on ``[,.]`` to leave the initial's period
            # intact: ``..., M. 2018`` → ``..., M.`` (not ``..., M``).
            authors_text = re.sub(r"(?<=[,.])\s+\d{4}[a-z]?\s*$", "", authors_text).strip()
            # Only rstrip a trailing period if the prior char is a lowercase
            # letter (``et al.`` → ``et al``). Don't strip after an initial
            # like ``Amaya, H.`` — that period belongs to the initial.
            if authors_text.endswith(".") and len(authors_text) >= 2 and authors_text[-2].islower():
                authors_text = authors_text[:-1]
            after = entry[m.end():].strip()
            tm = _TITLE_END_RE.search(after)
            if tm:
                title = after[: tm.start()].strip().rstrip(".")
                rest = after[tm.end():].strip()
            else:
                title = after.strip().rstrip(".")
                rest = ""
            return _extract_authors(authors_text), title, rest
        # Head looks APA but no year-anchored boundary found — fall through
        # to the generic heuristic rather than giving up entirely.

    # Natural-prose path: period after >=2 lowercase letters followed by
    # space + Capital letter. This avoids splitting at author initials
    # like "J. Smith".
    m = _SENTENCE_BOUNDARY_RE.search(entry)
    if not m:
        # No clear boundary — give up cleanly. The whole thing becomes
        # title; authors empty. The downstream verifier will still try a
        # title-based Semantic Scholar lookup.
        return [], entry.strip().rstrip("."), ""

    authors_text = entry[: m.start()].strip()
    after = entry[m.end():].strip()

    # Now find where the title ends — at the next ". " before a venue
    # or proper-noun start.
    tm = _TITLE_END_RE.search(after)
    if tm:
        title = after[: tm.start()].strip().rstrip(".")
        rest = after[tm.end():].strip()
    else:
        title = after.strip().rstrip(".")
        rest = ""

    authors = _extract_authors(authors_text)
    return authors, title, rest


# ─────────────────────────  Public entry point  ─────────────────────────


def parse_natural_prose_references(text: str) -> List[Dict[str, Any]]:
    """Parse a natural-prose reference list into structured entries.

    Each returned dict has the shape consumed downstream by the
    verification pipeline: ``{title, authors, year, venue, url, doi,
    raw_text, bibtex_key}``. ``authors`` is a list of strings.

    Returns an empty list if the input is empty OR appears to be one of
    the other supported formats (BibTeX / \\bibitem / GB/T 7714) — the
    caller should have routed those to their dedicated parsers first.

    Best-effort: a malformed entry that we can't decompose still gets
    a ``raw_text``-only stub with the heuristic title (the whole entry)
    so the verifier has SOMETHING to fuzz-match against Semantic Scholar.
    """
    if not text or not is_natural_prose_format(text):
        return []

    flat = _preprocess(text)
    if not flat:
        return []

    entries = _split_entries(flat)
    refs: List[Dict[str, Any]] = []
    for i, raw in enumerate(entries, start=1):
        authors, title, rest = _split_authors_title(raw)
        # Title is mandatory — without it the verifier has nothing to
        # look up. Skip the entry.
        if not title or len(title) < 5:
            continue
        year = _extract_year(raw)
        url = _extract_url(raw)
        doi = _extract_doi(raw)
        if _looks_like_orphan_container_stub(authors, raw):
            continue
        refs.append({
            "bibtex_key": f"natural_prose_ref_{i}",
            "title": title,
            "authors": authors,
            "year": year,
            "venue": _clean_venue(rest),
            "url": url,
            "doi": doi,
            "raw_text": raw,
        })

    return refs

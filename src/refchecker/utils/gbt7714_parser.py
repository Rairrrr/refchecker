"""GB/T 7714-2015 numbered-reference list parser.

GB/T 7714 is the Chinese national bibliographic standard used by nearly all
domestic academic publications. Reference lists look like:

    [1] Li T, Ma K, Guo X, et al. A Malicious Information Traceability Model
        Based on Neighborhood Similarity and Multiple Types of Interaction[J].
        IEEE Transactions on Computational Social Systems, 2024, 11(5): 5815-5827.
    [2] Leskovec J, Krause A, Guestrin C, et al. Cost-effective Outbreak
        Detection in Networks[C]//Proceedings of the 13th ACM SIGKDD
        International Conference on Knowledge Discovery and Data Mining,
        2007: 420-429.

The pattern is regular enough to parse deterministically — every reference
starts with ``[<integer>]`` and embeds a single-letter type marker in
square brackets (``[J]`` journal, ``[C]`` conference, ``[M]`` monograph,
``[D]`` dissertation, ``[N]`` newspaper, ``[R]`` report, ``[P]`` patent,
``[S]`` standard, ``[EB/OL]`` electronic).

The author list ends with ``et al.`` (English) or ``等`` (Chinese);
otherwise the parser falls back to "the last ``. `` before the type
marker" as the author/title boundary. After the type marker, ``<venue>,
<year>, <volume>(<issue>): <pages>`` is the canonical journal layout;
for conference proceedings the venue is preceded by ``//`` (which the
parser strips).

This file is intentionally **regex-only / no LLM** — the whole point of
this fork is deterministic reference extraction. If a ref doesn't match
the patterns here, we return ``None`` for it rather than guessing.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


__all__ = [
    "is_gbt7714_format",
    "parse_gbt7714_references",
]


# Numbered ref start marker: a bracketed integer at the start of a line
# (allow leading whitespace and optional non-printable indent characters).
_NUMBERED_LINE_RE = re.compile(r"^\s*\[\d+\]", re.MULTILINE)

# Single-letter type marker like [J], [C], [M], [D], [N], [R], [P], [S].
# Also covers two-letter electronic markers like [EB] or compound forms like
# [EB/OL]. The character class is restricted to ASCII uppercase letters and
# slash to avoid matching real square-bracketed citation IDs that wandered
# into the text.
_TYPE_MARKER_RE = re.compile(r"\[([A-Z]{1,3}(?:/[A-Z]{1,3})?)\]")

# Splitter that walks over the entire reference list, yielding
# ``[pre_text, num1, body1, num2, body2, ...]``. The integer in the
# bracketed marker is captured so we can preserve the original index.
_REF_SPLIT_RE = re.compile(r"(?m)^\s*\[(\d+)\]\s*")

# 4-digit year — anchored on word boundaries so we don't grab page numbers.
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")

# DOI in canonical 10.<registrant>/<suffix> form. GB/T 7714 doesn't mandate
# DOIs but some publishers append them; we extract opportunistically.
_DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s,]+")

# "et al." (and case variants) or the Chinese equivalent "等" — the author
# list terminator. ``等.`` and ``等,`` and ``等 .`` are all common.
_AUTHOR_LIST_END_RE = re.compile(
    r"(?P<marker>et\s*al\.?|等[\.\,，。]?)\s*",
    flags=re.IGNORECASE,
)


def is_gbt7714_format(text: str) -> bool:
    """Cheap pre-flight: does ``text`` look like a GB/T 7714 reference list?

    Two signals must both fire:

    * at least one line starts with ``[<integer>]``
    * at least one bracketed single-letter type marker is present
      (otherwise we're probably looking at a numbered list of something
      else, e.g. lecture notes or a TODO list)

    Returns False on empty / None input. Cheap enough to run as the third
    detection branch in the wrapper alongside the BibTeX and
    ``\\begin{thebibliography}`` checks.
    """
    if not text:
        return False
    has_numbered_line = bool(_NUMBERED_LINE_RE.search(text))
    if not has_numbered_line:
        return False
    return bool(_TYPE_MARKER_RE.search(text))


def parse_gbt7714_references(text: str) -> List[Dict[str, Any]]:
    """Split a GB/T 7714 block into individual reference dicts.

    Each returned dict has the shape consumed by the verification pipeline:
    ``{title, authors, year, venue, journal?, booktitle?, doi, raw_text,
    bibtex_key, type}``. ``authors`` is a list of strings (matching the
    BibTeX parser's output shape, not a list of dicts).

    Refs that fail to parse — no type marker, no recoverable title — are
    silently dropped. This matches the BibTeX parser's behaviour of
    returning fewer entries than the source contained when content is
    malformed.
    """
    if not text:
        return []

    parts = _REF_SPLIT_RE.split(text)
    # parts is now ``[pre_text, num1, body1, num2, body2, ...]``. The
    # zeroth element is everything before the first ``[N]`` marker
    # (usually empty / whitespace / a header line) and is skipped.
    refs: List[Dict[str, Any]] = []
    for i in range(1, len(parts) - 1, 2):
        try:
            ref_index = int(parts[i])
        except (TypeError, ValueError):
            continue
        body = parts[i + 1].strip()
        if not body:
            continue
        ref = _parse_single_ref(body, ref_index)
        if ref:
            refs.append(ref)
    return refs


# ─────────────────────────── internals ───────────────────────────


def _parse_single_ref(body: str, ref_index: int) -> Optional[Dict[str, Any]]:
    """Parse one reference body (the text after ``[<num>]``)."""

    # Strip the trailing period that almost every reference ends with so
    # downstream slicing doesn't need to think about it.
    body = body.strip().rstrip(".").strip()
    if not body:
        return None

    type_match = _TYPE_MARKER_RE.search(body)
    if not type_match:
        # No type marker means we can't reliably split title from venue.
        # Better to skip than to guess.
        return None

    ref_type = type_match.group(1)
    before_marker = body[: type_match.start()].rstrip(" ,.").strip()
    after_marker = body[type_match.end():]

    # Conference proceedings in GB/T 7714 are written as ``[C]//<venue>``.
    # The ``//`` and the comma/period after the type marker are noise.
    after_marker = after_marker.lstrip("/.,").strip()

    authors, title = _split_authors_and_title(before_marker)
    if not title:
        # Title is mandatory; without it the ref is unusable for matching.
        return None

    venue, year, doi = _parse_venue_year_doi(after_marker)

    ref: Dict[str, Any] = {
        "bibtex_key": f"gbt7714_ref_{ref_index}",
        "title": title,
        "authors": authors,
        "year": year,
        "venue": venue,
        "doi": doi,
        "raw_text": body,
        "type": ref_type,
    }

    # Map type markers to BibTeX-shaped venue fields so the existing
    # verification pipeline (which reads ``journal`` / ``booktitle``) sees
    # something familiar.
    if ref_type == "J":
        ref["journal"] = venue
    elif ref_type in ("C", "P"):
        # Conference / proceedings or patent — booktitle is the closest
        # BibTeX equivalent. CrossRef matches on either ``container-title``
        # or ``event``; both downstream checkers accept ``booktitle``.
        ref["booktitle"] = venue
    elif ref_type in ("M", "D", "R", "S", "N"):
        # Books, dissertations, reports, standards, newspapers: keep the
        # raw venue available but don't shoehorn into journal/booktitle.
        pass

    return ref


def _split_authors_and_title(text: str) -> Tuple[List[str], str]:
    """Split the pre-type-marker text into (authors, title).

    The author list terminator is one of:

    * ``et al.`` (or case variants) for English author lists
    * ``等`` (CJK ``and others``) for Chinese author lists
    * a sentence-ending ``. `` for short author lists with no ``et al.``

    The title is everything after the terminator, up to the type marker.
    """
    text = text.strip()
    if not text:
        return [], ""

    # 1. Prefer the explicit ``et al.`` / ``等`` terminator.
    match = _AUTHOR_LIST_END_RE.search(text)
    if match:
        author_section = text[: match.start()].rstrip(" ,.").strip()
        title_section = text[match.end():].strip().lstrip(".,").strip()
        return _split_author_list(author_section), title_section

    # 2. No explicit terminator — fall back to the last ``. `` that
    #    leaves at least one comma in the author section. This works for
    #    "Author A, Author B. Title text" but avoids splitting on
    #    "Vol. 12" style abbreviations inside the title (no comma there).
    candidates = [m.end() for m in re.finditer(r"\.\s+", text)]
    for end in reversed(candidates):
        author_section = text[: end - 2].rstrip()  # strip ``.`` and space
        title_section = text[end:].strip()
        if not author_section or not title_section:
            continue
        if "," in author_section:
            return _split_author_list(author_section), title_section

    # 3. Single author, no comma, no terminator — everything before the
    #    first ``. `` is the author, the rest is the title.
    if ". " in text:
        idx = text.index(". ")
        return [text[:idx].strip()], text[idx + 2:].strip()

    # 4. Unparseable structure — return empty authors and treat the whole
    #    text as title so the downstream verifier at least sees something
    #    searchable.
    return [], text


def _split_author_list(s: str) -> List[str]:
    """Split ``"Lastname Initials, Lastname Initials, ..."`` into entries.

    Comma is the canonical separator under GB/T 7714 — note that English
    BibTeX uses ``and`` while GB/T 7714 uses ``,``. We don't try to canonicalize
    the name shape (``Li T`` vs ``Li, T`` vs ``李涛``) here; that's the
    downstream matcher's job.
    """
    s = s.strip().rstrip(",").strip()
    if not s:
        return []
    parts = [p.strip() for p in s.split(",")]
    return [p for p in parts if p]


def _parse_venue_year_doi(text: str) -> Tuple[str, Optional[int], Optional[str]]:
    """Pull venue + year + DOI out of the text after the type marker.

    GB/T 7714 journal layout: ``<venue>, <year>, <vol>(<issue>): <pages>.``
    Conference layout (post ``//``):  ``<venue>, <year>: <pages>.``

    We anchor on the four-digit year — everything before it is the venue
    (with trailing punctuation trimmed). If no year exists, the entire
    text is taken as the venue.
    """
    text = text.strip().rstrip(".").strip()
    if not text:
        return "", None, None

    doi_match = _DOI_RE.search(text)
    doi = doi_match.group(0).rstrip(".,") if doi_match else None
    if doi_match:
        # Strip the DOI out before looking for the year so a DOI like
        # 10.1109/... doesn't confuse the year regex.
        text = (text[: doi_match.start()] + text[doi_match.end():]).strip()

    year_match = _YEAR_RE.search(text)
    if not year_match:
        return text.strip().rstrip(",.").strip(), None, doi

    year = int(year_match.group(0))
    venue = text[: year_match.start()].strip().rstrip(" ,.").strip()
    return venue, year, doi

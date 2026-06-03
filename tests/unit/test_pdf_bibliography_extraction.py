"""Unit tests for PDFProcessor.extract_bibliography_from_text.

The PDF reference-extraction pipeline runs against TEXT extracted by pypdf,
so we don't need real PDF files here — we just feed the function the kind
of strings pypdf produces and assert the right section is sliced out.

Coverage matrix:
    - English: REFERENCES / References / Bibliography / Works Cited
    - Chinese: 参考文献 (compact + tracked-out with full-width spaces)
    - Bilingual: paper with both English and Chinese headers
    - End markers: 致谢, Acknowledgments, 附录, Appendix
    - Defensive: no header, header too early ("cross-references" prose)
"""

from __future__ import annotations

import pytest

from refchecker.services.pdf_processor import PDFProcessor


# Fixture text padded with prose so the "skip first 20%" filter doesn't
# reject the bibliography header. The bib_headers regex deliberately
# refuses any match within the first 20% of the text to avoid catching
# in-body phrases like "cross-references" or "refer to".
def _pad(prose_chars: int = 800) -> str:
    return ("Lorem ipsum dolor sit amet, consectetur adipiscing elit. " * 20)[:prose_chars] + "\n"


@pytest.fixture
def processor():
    return PDFProcessor()


# ─────────────────────  English headers (regression)  ─────────────────────


def test_english_references_header_on_own_line(processor):
    text = _pad() + "\nREFERENCES\n[1] Smith J. A paper. Nature, 2020.\n[2] Jones K. Another paper. Science, 2021."
    bib = processor.extract_bibliography_from_text(text)
    assert "Smith J" in bib
    assert "Jones K" in bib
    # The header itself should be sliced out — only entries remain.
    assert not bib.lstrip().startswith("REFERENCES")


def test_english_numbered_section_header(processor):
    text = _pad() + "\n7. References\n[1] Smith J. A paper. Nature, 2020."
    bib = processor.extract_bibliography_from_text(text)
    assert "Smith J" in bib


def test_english_bibliography_variant(processor):
    text = _pad() + "\nBibliography\nDoe J., 2019, A book, Penguin."
    bib = processor.extract_bibliography_from_text(text)
    assert "Doe J" in bib


# ───────────────  Drop-cap / letter-spaced headers (H2 regression)  ──────────


def test_dropcap_references_header_split_across_lines(processor):
    """Two-column IEEE PDFs split the first letter of REFERENCES onto its own
    line, so pypdf yields 'R\\nEFERENCES'. Regression for the user PDF
    'A Malicious Information Traceability Model…' which sliced to 0 refs
    because no header pattern tolerated the drop-cap split."""
    text = (
        _pad()
        + "\nfuture work remains to be done.\nR\nEFERENCES\n"
        + "[1] L. Sun et al. A survey of false information. ACM Comput. Surv., 2023.\n"
        + "[2] G. Shrivastava et al. Defensive modeling of fake news. IEEE TCSS, 2020."
    )
    bib = processor.extract_bibliography_from_text(text)
    assert "[1] L. Sun" in bib
    assert "[2] G. Shrivastava" in bib


def test_letter_spaced_references_header(processor):
    """Tracked-out heading 'R E F E R E N C E S' (each letter spaced) must
    also be recognised."""
    text = (
        _pad()
        + "\nR E F E R E N C E S\n"
        + "[1] Smith J. A paper. Nature, 2020.\n[2] Jones K. Other. Science, 2021."
    )
    bib = processor.extract_bibliography_from_text(text)
    assert "Smith J" in bib
    assert "Jones K" in bib


# ───────────────────  Long-section truncation (H3 regression)  ───────────────


def test_long_reference_section_survives_old_50kb_cap(processor):
    """Review / survey papers legitimately have 200+ refs and 50-80KB
    reference sections. The old 50KB hard cap silently dropped trailing
    entries (user saw a clean verdict while ~30+ refs were never checked).
    A ~57KB list must now survive intact through its LAST entry."""
    entries = "\n".join(
        f"[{i}] Author {i}. Reference title number {i} padded with extra "
        f"words for realistic width. Journal of Testing, vol. {i}, 2020."
        for i in range(1, 501)
    )
    assert len(entries) > 50000, "fixture must exceed the OLD 50KB cap"
    # Header must clear the 20%-skip guard, so prepend enough body prose.
    prose = "This is body text of the paper that precedes the references. " * 600
    text = prose + "\nREFERENCES\n" + entries
    bib = processor.extract_bibliography_from_text(text)
    assert "[1] Author 1." in bib
    assert "[500] Author 500." in bib  # would be lost under the old 50KB cap


def test_oversized_bibliography_truncates_at_entry_boundary(processor):
    """Beyond the 200KB bound, truncation must land on a newline boundary so
    no half-entry leaks out, and the result stays within the bound."""
    from refchecker.services.pdf_processor import MAX_BIBLIOGRAPHY_CHARS

    entries = "\n".join(
        f"[{i}] Author {i}. A sufficiently long reference title to push the "
        f"whole section past the safety bound. Journal of Testing, 2020."
        for i in range(1, 2600)
    )
    assert len(entries) > MAX_BIBLIOGRAPHY_CHARS, "fixture must exceed the bound"
    prose = "This is body text of the paper that precedes the references. " * 2000
    text = prose + "\nREFERENCES\n" + entries
    bib = processor.extract_bibliography_from_text(text)
    assert len(bib) <= MAX_BIBLIOGRAPHY_CHARS
    # Entry-boundary cut → ends on a complete entry (every entry ends "2020.").
    assert bib.rstrip().endswith(".")


# ───────────────────  Author-bio tail stripping (M1 regression)  ─────────────


def test_stops_before_glued_author_biography(processor):
    """Author bios are frequently glued to the last reference with no
    separator: '…578-587.Wei Wu received the B.S. degree…'. The slice must
    end at the bio opener even without a leading newline."""
    refs = "Zhu, H., & Hu, B. (2018). Impact of information on public opinion. Physica A, 512, 578-587."
    bio = ("Wei Wu received the B.S. degree in 2007 and the Ph.D. degree in "
           "2024 from BUPT. She is currently with the School of Information.")
    text = _pad() + "\nREFERENCES\n" + refs + bio  # glued at '587.Wei'
    bib = processor.extract_bibliography_from_text(text)
    assert "Impact of information on public opinion" in bib
    assert "Wei Wu received" not in bib


def test_stops_before_be_degree_and_major_interests_bio(processor):
    """IEEE bios abbreviate degrees ('BE degree') and phrase interests as
    'major/research interests include' — both must end the slice."""
    bio = ("Xinming Zhou received the BE degree in communication engineering. "
           "Her major interests include privacy protection and image encryption.")
    text = _pad() + "\nREFERENCES\n[1] A. Author. A paper. Journal of Testing, 2020.\n" + bio
    bib = processor.extract_bibliography_from_text(text)
    assert "[1] A. Author" in bib
    assert "received the BE degree" not in bib
    assert "major interests" not in bib


# ─────────────────────  Chinese headers (the new work)  ─────────────────────


def test_chinese_canonical_header_compact_form(processor):
    """The most common shape: 「参考文献」on its own line, no tracking."""
    text = _pad() + "\n参考文献\n[1] 李涛. 一种溯源模型[J]. 学报, 2024.\n[2] 张三. 题目[J]. 期刊, 2023."
    bib = processor.extract_bibliography_from_text(text)
    assert "李涛" in bib
    assert "张三" in bib
    assert not bib.lstrip().startswith("参考文献")


def test_chinese_header_with_full_width_spaces(processor):
    """PDF extractors often render tracked-out CJK headings as 「参 考 文 献」
    or with U+3000 (CJK ideographic space): 「参　考　文　献」. Both
    must match."""
    # ASCII space version
    text1 = _pad() + "\n参 考 文 献\n[1] 李涛. 论文[J]. 期刊, 2024."
    bib1 = processor.extract_bibliography_from_text(text1)
    assert "李涛" in bib1, f"ASCII-space tracked header should match, got: {bib1!r}"

    # Full-width-space version (U+3000)
    text2 = _pad() + "\n参　考　文　献\n[1] 张三. 论文[J]. 学报, 2023."
    bib2 = processor.extract_bibliography_from_text(text2)
    assert "张三" in bib2, f"Full-width-space tracked header should match, got: {bib2!r}"


def test_chinese_numbered_section_header(processor):
    """「5 参考文献」/「5. 参考文献」 (numbered section style)."""
    text = _pad() + "\n5. 参考文献\n[1] 王五. 文献[J]. 报, 2022."
    bib = processor.extract_bibliography_from_text(text)
    assert "王五" in bib


def test_chinese_header_inline_first_ref(processor):
    """First ref starts on same line — common when the GB/T 7714 list
    starts with [1] right after the header."""
    text = _pad() + "\n参考文献 [1] 周六. 论文[J]. 期刊, 2024."
    bib = processor.extract_bibliography_from_text(text)
    assert "周六" in bib or "[1]" in bib


# ─────────────────────  End markers (where bib stops)  ─────────────────────


def test_english_end_marker_acknowledgments_is_stripped(processor):
    text = (
        _pad()
        + "\nReferences\n"
        + "[1] Smith J. A paper. Nature, 2020.\n"
        + "[2] Jones K. Another paper. Science, 2021.\n"
        + "\nAcknowledgments\n"
        + "We thank the funding agency for support."
    )
    bib = processor.extract_bibliography_from_text(text)
    assert "Smith J" in bib
    assert "Jones K" in bib
    assert "funding agency" not in bib, "Acknowledgments section must be excluded from bib"


def test_chinese_end_marker_zhixie_is_stripped(processor):
    """The Chinese 「致谢」 (acknowledgments) is the most common end marker
    after 参考文献 in domestic papers."""
    text = (
        _pad()
        + "\n参考文献\n"
        + "[1] 李涛. 论文[J]. 期刊, 2024.\n"
        + "[2] 张三. 题目[J]. 学报, 2023.\n"
        + "\n致谢\n"
        + "感谢国家自然科学基金的资助。"
    )
    bib = processor.extract_bibliography_from_text(text)
    assert "李涛" in bib
    assert "张三" in bib
    assert "感谢" not in bib, f"致谢 section must be excluded, got: {bib!r}"


def test_chinese_end_marker_fulu_is_stripped(processor):
    """「附录」 / 「附录 A」 is the second most common end marker."""
    text = (
        _pad()
        + "\n参考文献\n"
        + "[1] 李涛. 论文[J]. 期刊, 2024.\n"
        + "\n附录 A\n"
        + "表 A.1 实验数据"
    )
    bib = processor.extract_bibliography_from_text(text)
    assert "李涛" in bib
    assert "表 A.1" not in bib


def test_chinese_end_marker_jijinzizhu_is_stripped(processor):
    """「基金资助」 / 「作者贡献」 / 「数据可用性」 are all common in CSSCI papers."""
    text = (
        _pad()
        + "\n参考文献\n"
        + "[1] 李涛. 论文[J]. 期刊, 2024.\n"
        + "\n基金资助\n"
        + "本研究获得 XX 基金（编号 XXXX）资助。"
    )
    bib = processor.extract_bibliography_from_text(text)
    assert "李涛" in bib
    assert "基金（编号" not in bib


# ─────────────────────  Defensive: no header, ambiguous text  ─────────────────────


def test_returns_empty_when_no_header_found(processor):
    text = _pad() + "\nThis paper has no bibliography section at all. The end."
    bib = processor.extract_bibliography_from_text(text)
    assert bib == ""


def test_ignores_cross_references_in_body(processor):
    """If the word 'references' appears only in body prose (before the 20%
    mark), we must NOT slice at it. This is the regression that motivated
    the 20%-threshold guard in the original implementation."""
    # 'references' appears once at the very start of the document, never
    # again. There's no real bibliography here.
    text = "References to prior work are common in this paper.\n" + _pad(4000) + "\nThe end."
    bib = processor.extract_bibliography_from_text(text)
    assert bib == ""


def test_handles_empty_input_gracefully(processor):
    assert processor.extract_bibliography_from_text("") == ""
    assert processor.extract_bibliography_from_text(None) == ""


# ─────────────────────  Bilingual papers (both headers present)  ─────────────────────


def test_bilingual_paper_uses_last_header(processor):
    """Bilingual papers sometimes have an English abstract + references AND
    a Chinese 参考文献 — they're usually the same list in different
    languages. The function keeps the LAST match (closer to end of doc)
    which is normally the actual bibliography."""
    text = (
        _pad()
        + "\nReferences\n"
        + "[1] English-style citation here, 2020.\n"
        + _pad(1000)
        + "\n参考文献\n"
        + "[1] 李涛. 中文条目[J]. 期刊, 2024."
    )
    bib = processor.extract_bibliography_from_text(text)
    # The Chinese block comes last — that's what we expect to find.
    assert "李涛" in bib

"""Unit tests for the GB/T 7714 reference parser.

GB/T 7714 is the Chinese national standard for academic citations. The
parser is deterministic (regex-only, no LLM) per the no-LLM fork stance.
These tests pin the canonical happy-path layouts plus the edge cases
most likely to break a future refactor.
"""

from __future__ import annotations

import pytest

from refchecker.utils.gbt7714_parser import (
    is_gbt7714_format,
    parse_gbt7714_references,
)


# ────────────────────── detection ──────────────────────


def test_is_gbt7714_format_accepts_canonical_two_ref_block():
    text = (
        "[1] Li T, Ma K, Guo X, et al. A Malicious Information Traceability "
        "Model Based on Neighborhood Similarity and Multiple Types of "
        "Interaction[J]. IEEE Transactions on Computational Social Systems, "
        "2024, 11(5): 5815-5827.\n"
        "[2] Leskovec J, Krause A, Guestrin C, et al. Cost-effective "
        "Outbreak Detection in Networks[C]//Proceedings of the 13th ACM "
        "SIGKDD International Conference on Knowledge Discovery and Data "
        "Mining, 2007: 420-429."
    )
    assert is_gbt7714_format(text) is True


def test_is_gbt7714_format_rejects_bibtex():
    text = (
        "@article{li2024,\n"
        "  title = {Some title},\n"
        "  author = {Li, T.},\n"
        "  year = {2024},\n"
        "}"
    )
    assert is_gbt7714_format(text) is False


def test_is_gbt7714_format_rejects_plain_numbered_list_without_type_markers():
    # NOTE: this fixture intentionally contains NO bracketed type marker
    # (no "[J]", "[C]", etc.). Be careful when editing the strings below
    # — accidentally typing a type-marker-shaped token would make this
    # test pass for the wrong reason.
    text = (
        "[1] First item in a TODO list, no academic content\n"
        "[2] Second item, also non-academic\n"
        "[3] Third item, nothing structured here either"
    )
    # The single-letter bracketed type marker is what distinguishes a
    # citation list from any other bracketed enumeration. Without it we
    # must NOT claim this is a GB/T 7714 reference block.
    assert is_gbt7714_format(text) is False


def test_is_gbt7714_format_rejects_empty_and_none():
    assert is_gbt7714_format("") is False
    assert is_gbt7714_format(None) is False
    assert is_gbt7714_format("   \n\n\t   ") is False


# ────────────────────── canonical happy-path ──────────────────────


def test_parse_canonical_two_refs_from_user_report():
    """The exact two references the user pasted when reporting the
    missing GB/T 7714 support. If these ever stop parsing, the regression
    is by definition reportable from production telemetry."""
    text = (
        "[1] Li T, Ma K, Guo X, et al. A Malicious Information Traceability "
        "Model Based on Neighborhood Similarity and Multiple Types of "
        "Interaction[J]. IEEE Transactions on Computational Social Systems, "
        "2024, 11(5): 5815-5827.\n"
        "[2] Leskovec J, Krause A, Guestrin C, et al. Cost-effective "
        "Outbreak Detection in Networks[C]//Proceedings of the 13th ACM "
        "SIGKDD International Conference on Knowledge Discovery and Data "
        "Mining, 2007: 420-429."
    )
    refs = parse_gbt7714_references(text)
    assert len(refs) == 2

    ref1 = refs[0]
    assert ref1["bibtex_key"] == "gbt7714_ref_1"
    assert ref1["type"] == "J"
    assert ref1["year"] == 2024
    assert (
        ref1["title"]
        == "A Malicious Information Traceability Model Based on Neighborhood "
        "Similarity and Multiple Types of Interaction"
    )
    assert ref1["authors"] == ["Li T", "Ma K", "Guo X"]
    assert (
        ref1["venue"] == "IEEE Transactions on Computational Social Systems"
    )
    # Journal-type ref should populate the BibTeX-shaped ``journal`` alias
    # so the existing verifier sees a familiar field.
    assert ref1["journal"] == ref1["venue"]
    assert "booktitle" not in ref1

    ref2 = refs[1]
    assert ref2["bibtex_key"] == "gbt7714_ref_2"
    assert ref2["type"] == "C"
    assert ref2["year"] == 2007
    assert ref2["title"] == "Cost-effective Outbreak Detection in Networks"
    assert ref2["authors"] == ["Leskovec J", "Krause A", "Guestrin C"]
    # The ``//`` between [C] and the proceedings name must be stripped.
    assert ref2["venue"].startswith("Proceedings of the 13th ACM SIGKDD")
    assert "//" not in ref2["venue"]
    assert ref2["booktitle"] == ref2["venue"]
    assert "journal" not in ref2


# ────────────────────── edge cases ──────────────────────


def test_parse_handles_chinese_authors_with_dengmarker():
    text = (
        "[1] 李涛, 马凯, 郭旭, 等. 一种基于邻域相似性的恶意信息溯源模型"
        "[J]. 计算社会系统学报, 2024, 11(5): 5815-5827."
    )
    refs = parse_gbt7714_references(text)
    assert len(refs) == 1
    ref = refs[0]
    assert ref["authors"] == ["李涛", "马凯", "郭旭"]
    assert ref["title"] == "一种基于邻域相似性的恶意信息溯源模型"
    assert ref["venue"] == "计算社会系统学报"
    assert ref["year"] == 2024


def test_parse_single_author_no_et_al():
    text = (
        "[1] Knuth D E. The Art of Computer Programming[M]. "
        "Boston: Addison-Wesley, 1968."
    )
    refs = parse_gbt7714_references(text)
    assert len(refs) == 1
    ref = refs[0]
    assert ref["type"] == "M"
    assert ref["authors"] == ["Knuth D E"]
    assert ref["title"] == "The Art of Computer Programming"
    assert ref["year"] == 1968


def test_parse_strips_doi_before_year_lookup():
    text = (
        "[1] Smith J. A paper with a DOI[J]. Some Journal, "
        "10.1109/example.2023.001 2023, 5(1): 1-10."
    )
    refs = parse_gbt7714_references(text)
    assert len(refs) == 1
    ref = refs[0]
    assert ref["year"] == 2023
    assert ref["doi"] == "10.1109/example.2023.001"


def test_parse_drops_refs_without_type_marker():
    """A ref body without ``[J]/[C]/etc.`` is unparseable here — we
    intentionally skip it rather than guess. The neighbouring well-formed
    refs must still come through."""
    text = (
        "[1] First Author. A well-formed ref[J]. Venue, 2020, 1(1): 1-10.\n"
        "[2] Second Author. A bad ref with no type marker. Venue, 2020.\n"
        "[3] Third Author. Another well-formed[C]//Proceedings, 2021: 50-60."
    )
    refs = parse_gbt7714_references(text)
    assert len(refs) == 2
    assert refs[0]["bibtex_key"] == "gbt7714_ref_1"
    assert refs[1]["bibtex_key"] == "gbt7714_ref_3"


def test_parse_preserves_ref_index_from_source():
    """If the source uses non-sequential numbering (e.g. selected refs
    from a larger list), the parsed dict keeps the original index in the
    bibtex_key."""
    text = (
        "[5] Author A. Title A[J]. Venue, 2020.\n"
        "[12] Author B. Title B[C]//Proceedings, 2021."
    )
    refs = parse_gbt7714_references(text)
    assert [r["bibtex_key"] for r in refs] == [
        "gbt7714_ref_5",
        "gbt7714_ref_12",
    ]


def test_parse_returns_empty_for_unrelated_text():
    assert parse_gbt7714_references("") == []
    assert parse_gbt7714_references("just a paragraph of prose") == []
    assert parse_gbt7714_references(None) == []


def test_parse_handles_volume_issue_pages_in_venue_tail():
    text = (
        "[1] Vaswani A, Shazeer N, Parmar N, et al. Attention Is All You "
        "Need[C]//Advances in Neural Information Processing Systems, "
        "2017, 30: 5998-6008."
    )
    refs = parse_gbt7714_references(text)
    assert len(refs) == 1
    ref = refs[0]
    assert ref["year"] == 2017
    # The trailing ``, 30: 5998-6008`` should not pollute the venue name.
    assert ref["venue"] == "Advances in Neural Information Processing Systems"


def test_parse_handles_dissertation_type():
    text = (
        "[1] 张伟. 深度学习在自然语言处理中的应用[D]. 北京: 清华大学, 2022."
    )
    refs = parse_gbt7714_references(text)
    assert len(refs) == 1
    ref = refs[0]
    assert ref["type"] == "D"
    assert ref["authors"] == ["张伟"]
    assert ref["year"] == 2022
    # M/D/R/S/N refs should NOT shoehorn the venue into journal/booktitle.
    assert "journal" not in ref
    assert "booktitle" not in ref


def test_parse_handles_eb_ol_type_marker():
    """[EB/OL] (Electronic / Online) is a common GB/T 7714 marker for
    web resources. The parser's type-marker regex must accept slashed
    multi-letter forms."""
    text = (
        "[1] Smith J. An online resource[EB/OL]. example.com, 2023."
    )
    refs = parse_gbt7714_references(text)
    assert len(refs) == 1
    assert refs[0]["type"] == "EB/OL"

"""Regression tests for the corrupted source-title downgrade (P2-NEW).

Concrete failure case: ``references.bib`` entry #11, the ReAct paper (Yao et
al., 2023). Semantic Scholar's index stores the correct paper record (CorpusId
252762395 — right authors, right year) but its ``title`` field is the corrupted
fragment ``"LANGUAGE MODELS"`` (the tail of "...Acting in Language Models",
truncated and upper-cased during S2 ingestion). Real evidence:
data/cache/api_cache/semantic_scholar/9e2b6f73...json

Root cause of the false ❌: ``calculate_title_similarity`` returns exactly 0.7
for ``"language models"`` as a 26%-overlap substring of the full cited title.
That lands in a dead zone between the IdentityResolver floor (0.70 → accepted as
the same paper) and the ``verify_reference`` title check (0.80 → hard title
error). The paper's identity is confirmed, so the citation is NOT wrong — the
upstream record is.

The fix demotes such a title diff to an ``info_type='source_title_corruption'``
suggestion via ``text_utils.is_source_title_corruption``. A red-team review
(Codex) showed the first cut of the gate (substring + ``compare_authors``) could
be abused, so the gate now also requires the DB title to be *malformed*
(ALL-CAPS), the year to match, and a real >=80% author overlap (``compare_authors``
only checks count + first author for >5-author papers). These tests pin both the
intended downgrade AND the red-team boundaries.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

from refchecker.checkers.semantic_scholar import NonArxivReferenceChecker
from refchecker.checkers.local_semantic_scholar import LocalNonArxivReferenceChecker
from refchecker.utils.text_utils import is_source_title_corruption


# Verbatim corrupted Semantic Scholar record (from the cached response that
# produced the original bug). Note the corrupted title paired with the correct
# ReAct authors and year.
_CORRUPTED_REACT_CANDIDATE: Dict[str, Any] = {
    "paperId": "99832586d55f540f603637e458a292406a0ed75d",
    "externalIds": {"CorpusId": 252762395},
    "publicationVenue": None,
    "url": "https://www.semanticscholar.org/paper/99832586d55f540f603637e458a292406a0ed75d",
    "title": "LANGUAGE MODELS",
    "venue": "",
    "year": 2023,
    "isOpenAccess": False,
    "openAccessPdf": {"url": "", "status": None, "license": None},
    "journal": None,
    "authors": [
        {"authorId": "2093302161", "name": "Shunyu Yao"},
        {"authorId": "2144551262", "name": "Jeffrey Zhao"},
        {"authorId": "150978762", "name": "Dian Yu"},
        {"authorId": "2140321952", "name": "Nan Du"},
        {"authorId": "1697494", "name": "Izhak Shafran"},
        {"authorId": "144958935", "name": "Karthik Narasimhan"},
        {"authorId": "145144022", "name": "Yuan Cao"},
    ],
    "abstract": None,
}

_REACT_CITED_TITLE = "ReAct: Synergizing Reasoning and Acting in Language Models"
_REACT_AUTHORS = [
    "Shunyu Yao", "Jeffrey Zhao", "Dian Yu", "Nan Du",
    "Izhak Shafran", "Karthik Narasimhan", "Yuan Cao",
]


def _react_reference() -> Dict[str, Any]:
    return {
        "title": _REACT_CITED_TITLE,
        "authors": list(_REACT_AUTHORS),
        "year": 2023,
        "url": "https://openreview.net/forum?id=WE_vluYUL-X",
        "raw_text": (
            "Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., "
            "and Cao, Y. ReAct: Synergizing Reasoning and Acting in Language "
            "Models. ICLR 2023."
        ),
    }


# ───────────────────────── Live S2 integration ─────────────────────────


def _verify(checker, reference, candidate) -> Tuple[Optional[Dict], List[Dict], Optional[str]]:
    with patch.object(checker, "match_paper_by_title", return_value=None), \
         patch.object(checker, "search_paper", return_value=[candidate]):
        return checker.verify_reference(reference)


def test_react_corruption_demoted_to_suggestion_live_s2():
    """The identity-confirmed ReAct paper must not be a hard title error; it is
    demoted to info_type='source_title_corruption' (not warning, not error)."""
    _vd, errors, _u = _verify(NonArxivReferenceChecker(), _react_reference(), _CORRUPTED_REACT_CANDIDATE)

    assert not any(e.get("error_type") == "title" for e in errors), f"errors={errors!r}"
    assert not any(e.get("warning_type") == "title" for e in errors), f"errors={errors!r}"
    info = [e for e in errors if e.get("info_type") == "source_title_corruption"]
    assert info, f"expected source_title_corruption suggestion; errors={errors!r}"
    assert info[0].get("actual_value") == "LANGUAGE MODELS"
    assert info[0].get("cited_value")


def test_superstring_fabricated_title_stays_hard_error_live_s2():
    """Red-team (Codex): a fabricated superstring title over a real short paper
    must STAY a hard title error. The DB returns the clean, well-formed real
    title ("Attention Is All You Need"), which is a substring of the fabricated
    citation but is NOT all-caps — so the corruption gate must not fire."""
    attack_candidate = {
        "paperId": "fake", "externalIds": {"CorpusId": 1}, "publicationVenue": None,
        "url": "x", "title": "Attention Is All You Need", "venue": "", "year": 2017,
        "authors": [
            {"name": "Ashish Vaswani"}, {"name": "Noam Shazeer"}, {"name": "Niki Parmar"},
            {"name": "Jakob Uszkoreit"}, {"name": "Llion Jones"}, {"name": "Aidan N. Gomez"},
            {"name": "Lukasz Kaiser"}, {"name": "Illia Polosukhin"},
        ],
        "abstract": None,
    }
    attack_ref = {
        "title": "Attention Is All You Need: A Survey of New Methods",
        "authors": ["Ashish Vaswani", "Noam Shazeer", "Niki Parmar", "Jakob Uszkoreit",
                    "Llion Jones", "Aidan N. Gomez", "Lukasz Kaiser", "Illia Polosukhin"],
        "year": 2017,
        "url": "https://example.com/x",
        "raw_text": "Vaswani et al. Attention Is All You Need: A Survey of New Methods. 2017.",
    }
    _vd, errors, _u = _verify(NonArxivReferenceChecker(), attack_ref, attack_candidate)

    assert any(e.get("error_type") == "title" for e in errors), (
        f"fabricated superstring title was laundered to a non-error; errors={errors!r}"
    )
    assert not any(e.get("info_type") == "source_title_corruption" for e in errors), (
        f"corruption gate fired on a clean (non-malformed) DB title; errors={errors!r}"
    )


# ───────────────────────── Local S2 integration ─────────────────────────


def test_react_corruption_demoted_to_suggestion_local_s2():
    """Same corrupted S2 record via the LOCAL S2 path must yield the SAME
    verdict as live S2 (Codex MEDIUM-2: no live/local inconsistency)."""
    chk = LocalNonArxivReferenceChecker.__new__(LocalNonArxivReferenceChecker)
    chk._log_prefix = "local S2"
    chk.database_label = "Semantic Scholar"
    chk.database_key = "local_s2"
    chk.cache_dir = None
    with patch.object(chk, "get_paper_by_arxiv_id", return_value=None), \
         patch.object(chk, "get_paper_by_doi", return_value=None), \
         patch.object(chk, "find_best_match", return_value=dict(_CORRUPTED_REACT_CANDIDATE)):
        _vd, errors, _u = chk.verify_reference(_react_reference())

    assert not any(e.get("error_type") == "title" for e in errors), f"errors={errors!r}"
    assert any(e.get("info_type") == "source_title_corruption" for e in errors), (
        f"local S2 should demote the corrupted title like live S2; errors={errors!r}"
    )


# ───────────────────────── Gate-safety unit matrix ─────────────────────────
# Pins text_utils.is_source_title_corruption against every abuse path Codex
# raised, so the downgrade can never launder a wrong/fabricated citation.

_REACT_FOUND_AUTHORS = [{"name": n} for n in _REACT_AUTHORS]


def test_gate_true_for_allcaps_fragment_with_authors_and_year():
    assert is_source_title_corruption(
        _REACT_CITED_TITLE, "LANGUAGE MODELS",
        _REACT_AUTHORS, _REACT_FOUND_AUTHORS, 2023, 2023,
    ) is True


def test_gate_false_for_clean_titlecase_substring():
    # Codex superstring attack at the unit level: clean title-case DB title.
    assert is_source_title_corruption(
        "Attention Is All You Need: A Survey of New Methods",
        "Attention Is All You Need",
        ["Ashish Vaswani", "Noam Shazeer"],
        [{"name": "Ashish Vaswani"}, {"name": "Noam Shazeer"}],
        2017, 2017,
    ) is False


def test_gate_false_for_non_substring_title():
    assert is_source_title_corruption(
        _REACT_CITED_TITLE, "COMPLETELY UNRELATED WORDS",
        _REACT_AUTHORS, _REACT_FOUND_AUTHORS, 2023, 2023,
    ) is False


def test_gate_false_when_authors_mismatch():
    assert is_source_title_corruption(
        _REACT_CITED_TITLE, "LANGUAGE MODELS",
        ["Alice Smith", "Bob Jones"],
        [{"name": "Carol White"}, {"name": "Dave Black"}],
        2023, 2023,
    ) is False


def test_gate_false_when_year_mismatch():
    assert is_source_title_corruption(
        _REACT_CITED_TITLE, "LANGUAGE MODELS",
        _REACT_AUTHORS, _REACT_FOUND_AUTHORS, 2023, 2019,
    ) is False


def test_gate_false_for_partial_author_overlap_many_authors():
    # Codex HIGH-2: compare_authors only checks count + first author for >5
    # authors. A same-count list with only the first author correct must NOT
    # pass the gate's >=80% coverage requirement.
    cited = ["Shunyu Yao"] + [f"Fabricated {i}" for i in range(2, 9)]  # 8, only first real
    found = [{"name": "Shunyu Yao"}] + [{"name": f"Real Other {i}"} for i in range(2, 9)]  # 8
    assert is_source_title_corruption(
        _REACT_CITED_TITLE, "LANGUAGE MODELS", cited, found, 2023, 2023,
    ) is False


def test_gate_false_for_single_allcaps_word_acronym():
    # A single all-caps token (e.g. an acronym) is not the multi-word
    # truncation fingerprint and must not trigger the gate.
    assert is_source_title_corruption(
        _REACT_CITED_TITLE, "MODELS",
        _REACT_AUTHORS, _REACT_FOUND_AUTHORS, 2023, 2023,
    ) is False


def test_gate_false_when_year_missing():
    assert is_source_title_corruption(
        _REACT_CITED_TITLE, "LANGUAGE MODELS",
        _REACT_AUTHORS, _REACT_FOUND_AUTHORS, None, 2023,
    ) is False


def test_gate_false_for_allcaps_prefix_superstring():
    # Codex round-2 MEDIUM-A: a genuinely all-caps real short title used as a
    # PREFIX with a fabricated subtitle ("AI PLANNING" + ": ... SURVEY"). The
    # all-caps fingerprint alone is not proof of corruption; the prefix guard
    # must keep this a hard error.
    assert is_source_title_corruption(
        "AI PLANNING: A NEW FABRICATED SURVEY",
        "AI PLANNING",
        ["Dana Nau", "Malik Ghallab"],
        [{"name": "Dana Nau"}, {"name": "Malik Ghallab"}],
        2020, 2020,
    ) is False


def test_gate_false_for_duplicate_author_reuse():
    # Codex round-2 MEDIUM-B: 8 duplicate cited names must not all match a
    # single real found author to fake 100% coverage. One-to-one matching
    # gives 1/8 < 0.8. Title conditions (all-caps tail fragment, year) are
    # satisfied so the author check is what's under test.
    cited_dupes = ["Shunyu Yao"] * 8
    found_single = [{"name": "Shunyu Yao"}]
    assert is_source_title_corruption(
        _REACT_CITED_TITLE, "LANGUAGE MODELS",
        cited_dupes, found_single, 2023, 2023,
    ) is False


def test_allcaps_prefix_superstring_stays_hard_error_live_s2():
    # End-to-end variant of MEDIUM-A through verify_reference.
    attack_candidate = {
        "paperId": "fake2", "externalIds": {"CorpusId": 2}, "publicationVenue": None,
        "url": "x", "title": "AI PLANNING", "venue": "", "year": 2020,
        "authors": [{"name": "Dana Nau"}, {"name": "Malik Ghallab"}],
        "abstract": None,
    }
    attack_ref = {
        "title": "AI PLANNING: A NEW FABRICATED SURVEY",
        "authors": ["Dana Nau", "Malik Ghallab"],
        "year": 2020,
        "url": "https://example.com/y",
        "raw_text": "Nau & Ghallab. AI PLANNING: A New Fabricated Survey. 2020.",
    }
    _vd, errors, _u = _verify(NonArxivReferenceChecker(), attack_ref, attack_candidate)
    assert any(e.get("error_type") == "title" for e in errors), f"errors={errors!r}"
    assert not any(e.get("info_type") == "source_title_corruption" for e in errors), f"errors={errors!r}"

"""Unit tests for ``refchecker.checkers.cn_papers``.

Tests are mock-based so they are fast and offline. One optional integration
test is gated behind the ``network`` marker and only runs when explicitly
requested (``pytest -m network``).
"""

from __future__ import annotations

from typing import Any, Dict, List
from unittest.mock import patch

import pytest

from refchecker.checkers.cn_papers import (
    ChineseAcademicChecker,
    is_chinese_reference,
)


# ---------------------------------------------------------------- detector


class TestIsChineseReference:
    def test_cjk_in_title_is_chinese(self) -> None:
        ref = {"title": "深度学习", "authors": ["Smith"], "year": 2020}
        assert is_chinese_reference(ref) is True

    def test_cjk_in_author_is_chinese(self) -> None:
        ref = {
            "title": "A Survey of Deep Learning",
            "authors": ["化盈盈"],
            "year": 2020,
        }
        assert is_chinese_reference(ref) is True

    def test_cjk_in_authors_as_dicts_is_chinese(self) -> None:
        ref = {
            "title": "A Survey of Deep Learning",
            "authors": [{"name": "周志华"}],
            "year": 2020,
        }
        assert is_chinese_reference(ref) is True

    def test_cjk_in_venue_is_chinese(self) -> None:
        ref = {
            "title": "Some English Title",
            "authors": ["Generic Author"],
            "year": 2020,
            "venue": "计算机研究与发展",
        }
        assert is_chinese_reference(ref) is True

    def test_cjk_in_raw_text_is_chinese(self) -> None:
        ref = {
            "title": "Stripped English Fragment",
            "authors": ["Anon"],
            "year": 2020,
            "raw_text": "周志华. 机器学习. 清华大学出版社, 2016.",
        }
        assert is_chinese_reference(ref) is True

    def test_romanized_chinese_journal_is_chinese(self) -> None:
        ref = {
            "title": "Some article",
            "authors": ["Wang"],
            "year": 2020,
            "venue": "Journal of Computer Research and Development",
        }
        assert is_chinese_reference(ref) is True

    def test_pure_english_paper_is_not_chinese(self) -> None:
        ref = {
            "title": "Attention is All You Need",
            "authors": ["Ashish Vaswani"],
            "year": 2017,
            "venue": "NeurIPS",
        }
        assert is_chinese_reference(ref) is False

    def test_japanese_only_is_not_chinese(self) -> None:
        # Hiragana/katakana only — we do NOT want false positives on Japanese.
        ref = {
            "title": "ありがとう",
            "authors": ["Yamada"],
            "year": 2020,
        }
        assert is_chinese_reference(ref) is False

    def test_empty_reference_is_not_chinese(self) -> None:
        assert is_chinese_reference({}) is False

    def test_non_dict_reference_is_not_chinese(self) -> None:
        # Defensive: shouldn't blow up on malformed input.
        assert is_chinese_reference(None) is False  # type: ignore[arg-type]
        assert is_chinese_reference("just a string") is False  # type: ignore[arg-type]


# ---------------------------------------------------------- short-circuiting


class TestNonChineseShortCircuit:
    def test_english_reference_returns_none_without_network(self) -> None:
        """Non-Chinese references must NOT touch the network."""
        checker = ChineseAcademicChecker(email="test@example.com")
        ref = {
            "title": "Attention is All You Need",
            "authors": ["Ashish Vaswani"],
            "year": 2017,
            "venue": "NeurIPS",
        }

        with patch.object(checker, "_http_get_json") as fake_http:
            verified, errors, url = checker.verify_reference(ref)

        assert verified is None
        assert errors == []
        assert url is None
        fake_http.assert_not_called()

    def test_empty_title_short_circuits(self) -> None:
        checker = ChineseAcademicChecker()
        ref = {
            "title": "",
            "authors": ["周志华"],  # CJK author triggers is_chinese
            "year": 2016,
        }
        with patch.object(checker, "_http_get_json") as fake_http:
            verified, errors, url = checker.verify_reference(ref)

        assert verified is None
        assert errors == []
        assert url is None
        fake_http.assert_not_called()


# ----------------------------------------------------------- mocked OpenAlex


def _openalex_response(
    title: str,
    authors: List[str],
    year: int,
    doi: str = "10.7544/issn1000-1239.20190380",
) -> Dict[str, Any]:
    """Build a synthetic OpenAlex /works response body."""

    return {
        "meta": {"count": 1},
        "results": [
            {
                "id": "https://openalex.org/W1234567890",
                "doi": f"https://doi.org/{doi}",
                "title": title,
                "display_name": title,
                "publication_year": year,
                "language": "zh",
                "type": "journal-article",
                "authorships": [
                    {"author": {"display_name": name}} for name in authors
                ],
                "open_access": {"is_oa": False, "oa_url": None},
                "primary_location": {
                    "landing_page_url": f"https://doi.org/{doi}",
                },
                "ids": {"doi": f"https://doi.org/{doi}"},
            }
        ],
    }


def _empty_response(kind: str = "openalex") -> Dict[str, Any]:
    if kind == "openalex":
        return {"meta": {"count": 0}, "results": []}
    return {"message": {"items": []}}


class TestOpenAlexBackend:
    def test_successful_openalex_match_returns_verified(self) -> None:
        checker = ChineseAcademicChecker(email="test@example.com")
        ref = {
            "title": "深度学习模型可解释性研究综述",
            "authors": ["化盈盈"],
            "year": 2020,
            "venue": "计算机研究与发展",
        }

        oa_response = _openalex_response(
            "深度学习模型可解释性研究综述", ["化盈盈"], 2020
        )

        def fake_http(url: str, params: Dict[str, Any]) -> Dict[str, Any]:
            if "openalex" in url:
                return oa_response
            return _empty_response("crossref")

        with patch.object(checker, "_http_get_json", side_effect=fake_http):
            verified, errors, url = checker.verify_reference(ref)

        assert verified is not None
        assert verified.get("title") == "深度学习模型可解释性研究综述"
        assert errors == []
        assert url is not None
        assert url.startswith("http")

    def test_year_mismatch_emits_warning(self) -> None:
        checker = ChineseAcademicChecker(email="test@example.com")
        ref = {
            "title": "深度学习模型可解释性研究综述",
            "authors": ["化盈盈"],
            "year": 2019,  # wrong — upstream says 2020
            "venue": "计算机研究与发展",
        }

        oa_response = _openalex_response(
            "深度学习模型可解释性研究综述", ["化盈盈"], 2020
        )

        def fake_http(url: str, params: Dict[str, Any]) -> Dict[str, Any]:
            if "openalex" in url:
                return oa_response
            return _empty_response("crossref")

        with patch.object(checker, "_http_get_json", side_effect=fake_http):
            verified, errors, url = checker.verify_reference(ref)

        assert verified is not None
        year_warnings = [
            e for e in errors if e.get("warning_type") == "year"
        ]
        assert len(year_warnings) == 1
        assert year_warnings[0]["ref_year_correct"] == 2020

    def test_language_filter_present_on_openalex_query(self) -> None:
        """We must actually constrain to Chinese — otherwise we'd waste calls."""
        checker = ChineseAcademicChecker(email="test@example.com")
        ref = {
            "title": "深度学习模型可解释性研究综述",
            "authors": ["化盈盈"],
            "year": 2020,
        }

        captured: Dict[str, Any] = {}

        def fake_http(url: str, params: Dict[str, Any]) -> Dict[str, Any]:
            if "openalex" in url:
                captured["params"] = params
                return _empty_response("openalex")
            return _empty_response("crossref")

        with patch.object(checker, "_http_get_json", side_effect=fake_http):
            checker.verify_reference(ref)

        assert "params" in captured, "OpenAlex was never called"
        assert "language:zh" in captured["params"]["filter"]
        # When year provided it must combine with language filter, not replace it
        assert "publication_year:2020" in captured["params"]["filter"]


# ----------------------------------------------------------- mocked CrossRef


class TestCrossrefFallback:
    def test_crossref_match_when_openalex_misses(self) -> None:
        checker = ChineseAcademicChecker(email="test@example.com")
        ref = {
            "title": "深度学习模型可解释性研究综述",
            "authors": ["化盈盈"],
            "year": 2020,
            "venue": "计算机研究与发展",
        }

        crossref_response = {
            "message": {
                "items": [
                    {
                        "DOI": "10.7544/issn1000-1239.2020.20190380",
                        "title": ["深度学习模型可解释性研究综述"],
                        "author": [{"family": "化", "given": "盈盈"}],
                        "published": {"date-parts": [[2020, 6, 1]]},
                        "container-title": ["计算机研究与发展"],
                        "type": "journal-article",
                        "URL": "https://doi.org/10.7544/issn1000-1239.2020.20190380",
                    }
                ]
            }
        }

        def fake_http(url: str, params: Dict[str, Any]) -> Dict[str, Any]:
            if "openalex" in url:
                return _empty_response("openalex")
            return crossref_response

        with patch.object(checker, "_http_get_json", side_effect=fake_http):
            verified, errors, url = checker.verify_reference(ref)

        assert verified is not None
        assert verified.get("DOI", "").startswith("10.7544/")
        assert url is not None
        # The CSCD-prefix DOI bonus should at least not flag year errors here.
        assert not any(e.get("error_type") == "year" for e in errors)


# ----------------------------------------------------- both upstreams empty


class TestNoMatch:
    def test_unknown_chinese_reference_returns_none(self) -> None:
        """A fabricated Chinese ref with no upstream hits gets ``None``.

        This is the key behaviour difference that lets the surrounding hybrid
        checker distinguish a real Chinese paper from a fabricated one — the
        real one resolves via this checker, the fake one does not.
        """
        checker = ChineseAcademicChecker(email="test@example.com")
        ref = {
            "title": "编造的中文论文",
            "authors": ["假作者"],
            "year": 2099,
        }

        def fake_http(url: str, params: Dict[str, Any]) -> Dict[str, Any]:
            if "openalex" in url:
                return _empty_response("openalex")
            return _empty_response("crossref")

        with patch.object(checker, "_http_get_json", side_effect=fake_http):
            verified, errors, url = checker.verify_reference(ref)

        assert verified is None
        assert errors == []
        assert url is None


# --------------------------------------------------------- backend resilience


class TestBackendResilience:
    def test_openalex_exception_does_not_crash(self) -> None:
        checker = ChineseAcademicChecker(email="test@example.com")
        ref = {
            "title": "深度学习模型可解释性研究综述",
            "authors": ["化盈盈"],
            "year": 2020,
        }

        def fake_http(url: str, params: Dict[str, Any]) -> Dict[str, Any]:
            if "openalex" in url:
                raise RuntimeError("simulated openalex outage")
            return _empty_response("crossref")

        with patch.object(checker, "_http_get_json", side_effect=fake_http):
            # Must not raise; should fall through to "no match".
            verified, errors, url = checker.verify_reference(ref)

        assert verified is None
        assert errors == []
        assert url is None

    def test_unicode_round_trip_on_query(self) -> None:
        """Make sure CJK is forwarded verbatim — not double-encoded."""
        checker = ChineseAcademicChecker(email="test@example.com")
        ref = {
            "title": "深度学习模型可解释性研究综述",
            "authors": ["化盈盈"],
            "year": 2020,
        }

        captured: List[Dict[str, Any]] = []

        def fake_http(url: str, params: Dict[str, Any]) -> Dict[str, Any]:
            captured.append({"url": url, "params": dict(params)})
            if "openalex" in url:
                return _empty_response("openalex")
            return _empty_response("crossref")

        with patch.object(checker, "_http_get_json", side_effect=fake_http):
            checker.verify_reference(ref)

        # Confirm CJK characters survived without mangling.
        oa_call = next(c for c in captured if "openalex" in c["url"])
        assert "可解释性" in oa_call["params"]["search"]


# -------------------------------------------------------- integration (live)


@pytest.mark.network
def test_live_openalex_returns_real_chinese_paper() -> None:
    """Smoke test against the real OpenAlex API. Requires network.

    Skipped unless ``pytest -m network`` is passed. Uses a well-known
    real reference; failure means either OpenAlex changed its schema or
    network is unreachable from the test machine.
    """
    checker = ChineseAcademicChecker(email="refchecker-tests@example.com")
    ref = {
        "title": "深度学习模型可解释性研究综述",
        "authors": ["化盈盈"],
        "year": 2020,
        "venue": "计算机研究与发展",
    }
    verified, _errors, url = checker.verify_reference(ref)
    # We don't assert a hard match on the title (OpenAlex coverage of
    # Chinese papers is patchy), but the call must not crash. If a match
    # comes back, we expect a URL.
    if verified is not None:
        assert url is not None

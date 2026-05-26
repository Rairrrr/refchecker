"""
Tests for the silent-failure audit fixes (F-01, F-02, F-04) covering
``NonArxivReferenceChecker``'s `_api_failed` / `_failure_reason`
flag-setting on unrecoverable network-touching failures.

The flag tells the hybrid checker to distinguish "throttled / unreachable"
from "genuinely not found" so it can trigger a Phase 2 retry rather than
silently reporting a real paper as 无法核实.

Each helper is exercised with one of:
 - HTTP 429 returned on every attempt (rate limit exhausted)
 - ``requests.exceptions.RequestException`` raised every attempt (network)
 - HTTP 5xx returned (unexpected non-200/non-404 status)

We monkey-patch ``requests.Session.get`` (and the bare ``requests.get``
used by ``_get_paper_from_arxiv_api``) so no real network call is made.
We also short-circuit ``time.sleep`` and ``random.uniform`` to keep
tests fast.
"""

import threading
from unittest.mock import patch

import pytest
import requests

from refchecker.checkers.semantic_scholar import NonArxivReferenceChecker


class _MockResponse:
    """Minimal stand-in for a ``requests.Response`` covering only the
    attributes the checker touches: ``status_code``, ``headers``,
    ``.json()``, ``.text``, and ``.raise_for_status()``."""

    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.headers = {}
        self.text = text

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture
def checker():
    """Build a checker with the rate-limit / backoff knobs collapsed so
    a 429-retry path completes within the test's wall clock."""
    c = NonArxivReferenceChecker()
    c.max_retries = 2
    c.request_delay = 0.001
    c.backoff_factor = 1.0
    c.max_wait_seconds = 0.001
    # Reset thread-local flag explicitly — the fixture itself runs on
    # the main thread, which is where the helpers we test will execute.
    c._tls = threading.local()
    return c


# ---------------------------------------------------------------------------
# F-01a — _get_paper_by_arxiv_id_uncached
# ---------------------------------------------------------------------------


def test_arxiv_id_lookup_sets_flag_on_persistent_429(checker):
    """A 429 on every attempt should leave ``_api_failed=True`` so callers
    treat the miss as retryable, not as a clean "not in S2"."""

    def fake_get(_self, _url, **_kwargs):
        return _MockResponse(429)

    with (
        patch.object(requests.Session, "get", fake_get),
        patch("refchecker.checkers.semantic_scholar.time.sleep", return_value=None),
        patch("refchecker.checkers.semantic_scholar.random.uniform", return_value=0),
    ):
        result = checker._get_paper_by_arxiv_id_uncached("1706.03762")

    assert result is None
    assert checker._api_failed is True
    assert checker._failure_reason == "rate_limited_or_timeout"


def test_arxiv_id_lookup_sets_flag_on_request_exception(checker):
    """Final-attempt ``RequestException`` (timeout, ConnectionError, etc.)
    must set the flag, not fall through silently as a "not found"."""

    def fake_get(_self, _url, **_kwargs):
        raise requests.exceptions.ConnectionError("boom")

    with (
        patch.object(requests.Session, "get", fake_get),
        patch("refchecker.checkers.semantic_scholar.time.sleep", return_value=None),
    ):
        result = checker._get_paper_by_arxiv_id_uncached("1706.03762")

    assert result is None
    assert checker._api_failed is True
    assert checker._failure_reason == "rate_limited_or_timeout"


def test_arxiv_id_lookup_sets_flag_on_5xx(checker):
    """An unexpected non-200/non-404/non-429 status (e.g. 503) is the
    most insidious case — without the flag it would silently look like
    a clean 404 miss."""

    def fake_get(_self, _url, **_kwargs):
        return _MockResponse(503)

    with (
        patch.object(requests.Session, "get", fake_get),
        patch("refchecker.checkers.semantic_scholar.time.sleep", return_value=None),
    ):
        result = checker._get_paper_by_arxiv_id_uncached("1706.03762")

    assert result is None
    assert checker._api_failed is True
    assert checker._failure_reason == "rate_limited_or_timeout"


def test_arxiv_id_lookup_does_not_set_flag_on_clean_404(checker):
    """Sanity guard: a genuine 404 must NOT poison the flag — otherwise
    every "paper not in S2" would loop the hybrid checker for nothing."""

    def fake_get(_self, _url, **_kwargs):
        return _MockResponse(404)

    with patch.object(requests.Session, "get", fake_get):
        result = checker._get_paper_by_arxiv_id_uncached("9999.99999")

    assert result is None
    assert checker._api_failed is False
    assert checker._failure_reason is None


# ---------------------------------------------------------------------------
# F-01b — _match_paper_by_title_uncached
# ---------------------------------------------------------------------------


def test_title_match_sets_flag_on_persistent_429(checker):
    def fake_get(_self, _url, **_kwargs):
        return _MockResponse(429)

    with (
        patch.object(requests.Session, "get", fake_get),
        patch("refchecker.checkers.semantic_scholar.time.sleep", return_value=None),
        patch("refchecker.checkers.semantic_scholar.random.uniform", return_value=0),
    ):
        result = checker._match_paper_by_title_uncached("Attention Is All You Need")

    assert result is None
    assert checker._api_failed is True
    assert checker._failure_reason == "rate_limited_or_timeout"


def test_title_match_sets_flag_on_request_exception(checker):
    def fake_get(_self, _url, **_kwargs):
        raise requests.exceptions.Timeout("slow")

    with (
        patch.object(requests.Session, "get", fake_get),
        patch("refchecker.checkers.semantic_scholar.time.sleep", return_value=None),
    ):
        result = checker._match_paper_by_title_uncached("Attention Is All You Need")

    assert result is None
    assert checker._api_failed is True
    assert checker._failure_reason == "rate_limited_or_timeout"


def test_title_match_sets_flag_on_5xx(checker):
    def fake_get(_self, _url, **_kwargs):
        return _MockResponse(500)

    with (
        patch.object(requests.Session, "get", fake_get),
        patch("refchecker.checkers.semantic_scholar.time.sleep", return_value=None),
    ):
        result = checker._match_paper_by_title_uncached("Attention Is All You Need")

    assert result is None
    assert checker._api_failed is True
    assert checker._failure_reason == "rate_limited_or_timeout"


def test_title_match_does_not_set_flag_on_clean_400(checker):
    """Sanity guard: 400/404 are clean misses, not retryable failures."""

    def fake_get(_self, _url, **_kwargs):
        return _MockResponse(404)

    with patch.object(requests.Session, "get", fake_get):
        result = checker._match_paper_by_title_uncached("Definitely Not A Real Paper")

    assert result is None
    assert checker._api_failed is False


# ---------------------------------------------------------------------------
# F-02 — _get_paper_from_arxiv_api split exception handling
# ---------------------------------------------------------------------------


def test_arxiv_api_sets_flag_on_network_error(checker):
    """Network-level failure when calling the export.arxiv.org API must
    set the flag with ``arxiv_api_network_error`` so callers know the
    miss is "ArXiv unreachable", not "paper not in ArXiv"."""

    def fake_get(_url, **_kwargs):
        raise requests.exceptions.ConnectionError("dns broke")

    with patch("refchecker.checkers.semantic_scholar.requests.get", fake_get):
        result = checker._get_paper_from_arxiv_api("2507.08846")

    assert result is None
    assert checker._api_failed is True
    assert checker._failure_reason == "arxiv_api_network_error"


def test_arxiv_api_sets_flag_on_5xx(checker):
    """``raise_for_status`` for a 5xx raises ``HTTPError`` which is a
    ``RequestException`` — should be caught by the network branch."""

    def fake_get(_url, **_kwargs):
        return _MockResponse(503, text="<html>down</html>")

    with patch("refchecker.checkers.semantic_scholar.requests.get", fake_get):
        result = checker._get_paper_from_arxiv_api("2507.08846")

    assert result is None
    assert checker._api_failed is True
    assert checker._failure_reason == "arxiv_api_network_error"


def test_arxiv_api_does_not_set_flag_on_parse_failure(checker):
    """A successful 200 with malformed XML body is NOT retryable — the
    same broken response would parse identically. Leaving the flag clear
    prevents the hybrid checker from running a pointless Phase 2."""

    def fake_get(_url, **_kwargs):
        # Valid HTTP status, but the body is not parseable XML.
        return _MockResponse(200, text="this is not <xml />")

    with patch("refchecker.checkers.semantic_scholar.requests.get", fake_get):
        result = checker._get_paper_from_arxiv_api("2507.08846")

    assert result is None
    assert checker._api_failed is False


def test_arxiv_api_uses_fast_timeout(checker):
    seen = {}

    def fake_get(_url, **kwargs):
        seen.update(kwargs)
        return _MockResponse(200, text="<not-xml>")

    with patch("refchecker.checkers.semantic_scholar.requests.get", fake_get):
        result = checker._get_paper_from_arxiv_api("2507.08846")

    assert result is None
    assert seen["timeout"] <= 8.0
    assert checker._failure_reason is None


# ---------------------------------------------------------------------------
# F-04 — CorpusID lookup inside verify_reference
# ---------------------------------------------------------------------------


def test_corpus_id_lookup_sets_flag_on_request_exception(checker):
    """The CorpusID block inside ``verify_reference`` previously did
    ``break`` on a final-attempt RequestException without setting the
    flag. After the fix, the reference comes back with an ``api_failure``
    error and the flag is asserted as set."""

    def fake_get(_self, _url, **_kwargs):
        raise requests.exceptions.ConnectionError("network down")

    reference = {
        "title": "Some Paper",
        "authors": ["X. Author"],
        "year": 2023,
        "url": "https://api.semanticscholar.org/CorpusID:1234567",
        "raw_text": "X. Author. Some Paper. 2023.",
    }

    with (
        patch.object(requests.Session, "get", fake_get),
        patch("refchecker.checkers.semantic_scholar.time.sleep", return_value=None),
    ):
        verified, errors, url = checker.verify_reference(reference)

    assert verified is None
    assert url is None
    # The flag should have been set during the CorpusID loop.
    assert checker._api_failed is True
    assert checker._failure_reason == "rate_limited_or_timeout"
    # And ``verify_reference`` should surface it as an ``api_failure``
    # rather than the silent "paper genuinely not found" empty list.
    assert any(err.get("error_type") == "api_failure" for err in errors)

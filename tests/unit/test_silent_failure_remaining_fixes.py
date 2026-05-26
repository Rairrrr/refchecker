"""
Regression tests for the remaining silent-failure audit fixes
(F-03, F-05, F-08, F-09).

Each fix surfaces a previously-invisible failure mode so the hybrid
checker's "unverified" error detail (or downstream log stream) can
distinguish real-but-mislabelled / network-failed cases from "paper
genuinely not found anywhere".

F-10 and F-11 are observability-only changes (a DEBUG → WARNING
upgrade and a tri-state sentinel for an internal helper); F-11 is
tested loosely below, and F-10 is left untested intentionally (a
WARNING-level log on an exception inside a defensive try/except is
hard to exercise cleanly without contorting the production code path).
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import CancelledError, Future
from unittest.mock import MagicMock, patch

from refchecker.checkers.enhanced_hybrid_checker import EnhancedHybridReferenceChecker


# ─────────────────────────── Fixture helpers ──────────────────────────


def _make_minimal_checker() -> EnhancedHybridReferenceChecker:
    """Build a stripped-down ``EnhancedHybridReferenceChecker`` without
    invoking real network checkers. Bypasses ``__init__`` for speed and
    deterministic control over which sub-checkers are exercised.
    """
    checker = EnhancedHybridReferenceChecker.__new__(EnhancedHybridReferenceChecker)
    checker.local_db = None
    checker.local_db_checkers = []
    checker.arxiv_citation = None
    checker.semantic_scholar = None
    checker.crossref = None
    checker.openalex = None
    checker.dblp = None
    checker.acl_anthology = None
    checker.cn_papers = None
    checker.openreview = None
    checker.contact_email = None
    checker.debug_mode = False
    checker.cache_dir = None
    checker.db_paths = {}
    checker.retry_base_delay = 0
    checker.max_retry_delay = 0
    checker.retry_backoff_factor = 1
    checker._api_retry_sleep_time = 0.0
    checker._api_time_lock = threading.Lock()
    # Orchestrator observability counters (normally initialized in __init__).
    checker._fanout_cancelled_count = 0
    checker._identity_rejected_count = 0
    api_names = [
        'arxiv_citation', 'local_db', 'semantic_scholar', 'crossref',
        'openalex', 'dblp', 'openreview', 'acl_anthology', 'cn_papers',
        'webpage',
    ]
    checker.api_stats = {
        k: {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0}
        for k in api_names
    }
    checker._api_total_time = {k: 0.0 for k in api_names}
    checker._api_sem_wait_time = {k: 0.0 for k in api_names}
    checker._api_semaphores = {k: threading.Semaphore(100) for k in api_names}
    return checker


class _CompleteButMismatchedChecker:
    """Returns a verified_data tuple with full fields (title + authors)
    that LOOKS like a successful hit but is intentionally a different
    paper than the cited reference. The identity resolver must reject
    it because the title and authors don't actually match.
    """

    def __init__(self):
        self.calls = 0

    def verify_reference(self, reference):
        self.calls += 1
        return (
            {
                'title': 'A Completely Different Paper That Happens To Be In DBLP',
                'authors': [
                    {'name': 'Some Author'},
                    {'name': 'Another Author'},
                ],
                'year': 2018,
                'venue': 'ICML',
            },
            [],
            'https://dblp.org/rec/some-different-paper',
        )


class _NotFoundChecker:
    """Returns ``(None, [], None)`` — clean miss, no error."""

    def verify_reference(self, reference):
        return None, [], None


# ═════════════════════════════════════════════════════════════════════
# F-03: identity-rejected near-miss surfaces in failed_apis
# ═════════════════════════════════════════════════════════════════════


def test_f03_identity_rejected_candidates_surface_in_failed_apis():
    """When a fallback API returns a data-complete result that the
    identity resolver rejects (title/author mismatch with the cited
    reference), the near-miss must be appended to ``failed_apis`` with
    ``failure_type='identity_rejected'`` so the final "unverified"
    error detail mentions it instead of saying "not found anywhere".
    """
    checker = _make_minimal_checker()
    # DBLP returns a data-complete but identity-mismatched result.
    checker.dblp = _CompleteButMismatchedChecker()
    # No other fallback APIs — DBLP is the only thing that fires.

    reference = {
        'title': 'A Wholly Unrelated Title About Quantum Computing',
        'authors': ['Alice Quantum', 'Bob Quantum'],
        'year': 2024,
        'venue': 'Nature',
    }

    failed_apis: list = []
    attempted_apis: list = []

    result, _incomplete = checker._verify_non_arxiv_parallel(
        reference, failed_apis, attempted_apis, skip_ss=True,
    )

    assert result is None, (
        "DBLP returned a candidate the identity resolver rejected; the "
        "fallback should not pick it as the accepted result"
    )
    assert checker.dblp.calls == 1
    # The near-miss must be tracked in failed_apis with the expected
    # failure_type, so _build_unverified_error_details mentions it.
    identity_rejections = [
        entry for entry in failed_apis
        if entry.get('failure_type') == 'identity_rejected'
    ]
    assert identity_rejections, (
        "F-03 regression: identity-rejected DBLP near-miss must appear "
        "in failed_apis so the final unverified error detail can mention "
        "it; got failed_apis=" + repr(failed_apis)
    )
    entry = identity_rejections[0]
    assert entry['name'] == 'dblp'
    assert entry.get('active') is True
    # The detail should mention the identity-mismatch reason.
    detail = entry.get('failure_detail', '')
    assert 'identity resolver' in detail.lower() or 'rejected' in detail.lower(), (
        f"failure_detail should describe the identity rejection; got {detail!r}"
    )


def test_f03_pure_not_found_does_not_emit_identity_rejected():
    """Sanity guard: when the fallback APIs all return clean misses
    (no candidate at all), ``failed_apis`` must NOT have a synthetic
    ``identity_rejected`` entry."""
    checker = _make_minimal_checker()
    checker.dblp = _NotFoundChecker()

    reference = {
        'title': 'Some Genuinely-Missing Paper',
        'authors': ['Author A'],
        'year': 2024,
    }

    failed_apis: list = []
    attempted_apis: list = []

    result, _incomplete = checker._verify_non_arxiv_parallel(
        reference, failed_apis, attempted_apis, skip_ss=True,
    )

    assert result is None
    identity_rejections = [
        entry for entry in failed_apis
        if entry.get('failure_type') == 'identity_rejected'
    ]
    assert not identity_rejections, (
        "should not synthesize an identity_rejected entry when no "
        "candidate was found at all"
    )


# ═════════════════════════════════════════════════════════════════════
# F-05: webpage Phase 4 exception is appended to failed_apis
# ═════════════════════════════════════════════════════════════════════


def test_f05_webpage_failure_appended_to_failed_apis():
    """When the Phase 4 ``WebPageChecker`` instantiation or call raises,
    the failure must be recorded in ``failed_apis`` (with name='webpage'
    and failure_type='other') so the final unverified error detail
    surfaces the webpage failure instead of only logging at DEBUG.
    """
    checker = _make_minimal_checker()
    # No checkers — verify_reference will fall straight through to
    # Phase 4. The reference must carry a URL to enter Phase 4.
    reference = {
        'title': 'A Web-Only Resource',
        'authors': [],
        'year': 2024,
        'url': 'https://example.com/somepaper',
        'cited_url': 'https://example.com/somepaper',
    }

    # Patch the WebPageChecker import inside the Phase 4 block so the
    # constructor raises; the except handler should catch it, append a
    # 'webpage' entry to failed_apis, and rebuild the error summary.
    with patch(
        'refchecker.checkers.webpage_checker.WebPageChecker',
        side_effect=RuntimeError('synthetic webpage init failure'),
    ):
        verified_data, errors, url = checker.verify_reference(reference)

    # Verdict must remain "unverified" — no incorrect verified result.
    assert verified_data is None
    assert url is None
    assert any(
        err.get('error_type') == 'unverified'
        for err in errors
    ), "should still report unverified"

    # The unverified-detail string must mention the webpage failure.
    detail = next(
        (err.get('error_details', '') for err in errors
         if err.get('error_type') == 'unverified'),
        '',
    )
    assert 'webpage' in detail.lower() or 'web page' in detail.lower(), (
        f"F-05 regression: webpage failure must appear in unverified "
        f"error detail; got {detail!r}"
    )


# ═════════════════════════════════════════════════════════════════════
# F-08: _verify_arxiv_parallel handles future.result() exceptions
# ═════════════════════════════════════════════════════════════════════


def test_f08_arxiv_parallel_future_cancellation_does_not_crash():
    """A ``CancelledError`` (or any exception) bubbling out of
    ``future.result()`` in ``_verify_arxiv_parallel`` must be caught and
    recorded in ``failed_apis``, not propagate up as ``check_failed``.

    We can't easily reproduce a real pool-shutdown cancellation in a
    unit test, but the contract is the same: any exception raised by
    .result() should be turned into a tracked failure.
    """
    checker = _make_minimal_checker()
    checker.arxiv_citation = MagicMock()
    checker.semantic_scholar = MagicMock()

    # Build two synthetic futures: one raises CancelledError on result(),
    # the other raises a generic exception. Both report not-cancelled so
    # the for-loop will call .result() (which raises) on each.
    # The F-08 try/except must catch and convert both into failed_apis
    # entries instead of letting them propagate.
    cancelled_future = Future()
    cancelled_future.set_exception(CancelledError())

    broken_future = Future()
    broken_future.set_exception(RuntimeError('synthetic boom'))

    fake_futures = {
        'arxiv_citation': cancelled_future,
        'semantic_scholar': broken_future,
    }

    # Patch ThreadPoolExecutor's submit() to return our synthetic
    # futures keyed by call order. We're testing the for-loop in
    # _verify_arxiv_parallel, so we need pool.submit to populate the
    # ``futures`` dict that subsequent .result() calls iterate over.
    submitted = []

    class _FakePool:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def submit(self, fn, *args, **kwargs):
            # The first call is for arxiv_citation, the second for
            # semantic_scholar. Return our pre-built futures in order.
            name = args[0] if args else None
            submitted.append(name)
            return fake_futures.get(name)

        def shutdown(self, *args, **kwargs):
            pass

    failed_apis: list = []
    attempted_apis: list = []

    with patch(
        'refchecker.checkers.enhanced_hybrid_checker.ThreadPoolExecutor',
        _FakePool,
    ):
        result = checker._verify_arxiv_parallel(
            {'title': 'X'}, failed_apis, attempted_apis,
        )

    # Both futures raised — the loop should have returned None without
    # propagating either exception.
    assert result is None
    # Both failures should have been recorded in failed_apis with
    # failure_type='other' (the F-08 catch-all path).
    failure_names = {entry['name'] for entry in failed_apis}
    assert 'arxiv_citation' in failure_names, (
        "F-08 regression: CancelledError from arxiv_citation future was "
        "not recorded as a tracked failure"
    )
    assert 'semantic_scholar' in failure_names, (
        "F-08 regression: RuntimeError from semantic_scholar future was "
        "not recorded as a tracked failure"
    )
    for entry in failed_apis:
        assert entry['failure_type'] == 'other'
        assert entry.get('active') is True


def test_i9_arxiv_parallel_fast_returns_safe_semantic_scholar_match():
    checker = _make_minimal_checker()
    release_arxiv = threading.Event()

    class _SlowArxivChecker:
        def extract_arxiv_id(self, reference):
            return '1234.56789', None

        def verify_reference(self, reference):
            release_arxiv.wait(3)
            return (
                {
                    'title': 'Authoritative ArXiv Result',
                    'authors': [{'name': 'Ada Lovelace'}],
                    'year': 2024,
                },
                [],
                'https://arxiv.org/abs/1234.56789',
            )

    class _FastSemanticScholarChecker:
        def verify_reference(self, reference):
            return (
                {
                    'title': 'Fast Semantic Scholar Result',
                    'authors': [{'name': 'Ada Lovelace'}],
                    'year': 2024,
                    'externalIds': {'ArXiv': '1234.56789'},
                },
                [],
                'https://semanticscholar.org/paper/safe',
            )

        def get_venue_from_paper_data(self, paper_data):
            return None

    checker.arxiv_citation = _SlowArxivChecker()
    checker.semantic_scholar = _FastSemanticScholarChecker()
    reference = {
        'title': 'Fast Semantic Scholar Result',
        'authors': ['Ada Lovelace'],
        'year': 2024,
        'url': 'https://arxiv.org/abs/1234.56789',
    }

    try:
        start = time.perf_counter()
        result = checker._verify_arxiv_parallel(reference, [], [])
        elapsed = time.perf_counter() - start
    finally:
        release_arxiv.set()

    assert result[0]['title'] == 'Fast Semantic Scholar Result'
    assert elapsed < 0.5
    # Counter semantics regression guard (cb20e72): the I9 fast-path must
    # bump ``_fanout_cancelled_count`` even though the ArXiv future was
    # already running when ``cancel()`` was called. The previous logic
    # counted only cancel-successes and stayed stuck at 0; this assert
    # forces the early-exit-event accounting to keep working.
    assert checker._fanout_cancelled_count == 1, (
        "I9 fast-path fired (result came from SS, elapsed < 0.5 s) but "
        "_fanout_cancelled_count did not increment by exactly 1; the "
        "counter semantics may have regressed back to cancel-success "
        "counting"
    )


def test_i9_arxiv_parallel_waits_when_semantic_scholar_has_title_error():
    checker = _make_minimal_checker()

    class _AuthoritativeArxivChecker:
        def extract_arxiv_id(self, reference):
            return '1234.56789', None

        def verify_reference(self, reference):
            time.sleep(0.05)
            return (
                {
                    'title': 'Authoritative ArXiv Result',
                    'authors': [{'name': 'Ada Lovelace'}],
                    'year': 2024,
                    'externalIds': {'ArXiv': '1234.56789'},
                },
                [],
                'https://arxiv.org/abs/1234.56789',
            )

    class _UnsafeSemanticScholarChecker:
        def verify_reference(self, reference):
            return (
                {
                    'title': 'Unsafe Semantic Scholar Result',
                    'authors': [{'name': 'Ada Lovelace'}],
                    'year': 2024,
                    'externalIds': {'ArXiv': '1234.56789'},
                },
                [{'error_type': 'title', 'error_details': 'title mismatch'}],
                'https://semanticscholar.org/paper/unsafe',
            )

        def get_venue_from_paper_data(self, paper_data):
            return None

    checker.arxiv_citation = _AuthoritativeArxivChecker()
    checker.semantic_scholar = _UnsafeSemanticScholarChecker()
    reference = {
        'title': 'Authoritative ArXiv Result',
        'authors': ['Ada Lovelace'],
        'year': 2024,
        'url': 'https://arxiv.org/abs/1234.56789',
    }

    result = checker._verify_arxiv_parallel(reference, [], [])

    assert result[0]['title'] == 'Authoritative ArXiv Result'
    # Counter semantics regression guard: the I9 fast-path was refused
    # (SS returned a title error), so we must NOT have bumped the
    # counter. The merge path eventually returned arxiv_result; that's
    # not an "early-exit event".
    assert checker._fanout_cancelled_count == 0, (
        "SS returned a title-error blocking the I9 fast-path; "
        "_fanout_cancelled_count must stay at 0 in this branch"
    )


# ═════════════════════════════════════════════════════════════════════
# F-09: identity_resolver.resolve() logs malformed candidates
# ═════════════════════════════════════════════════════════════════════


def test_f09_resolver_logs_malformed_candidate(caplog):
    """``IdentityResolver.resolve()`` silently skips entries that are
    neither a ``(score, dict)`` tuple nor a bare dict. Schema changes
    in upstream API responses (e.g. an integer slipping in where a dict
    was expected) would otherwise be invisible.

    After F-09, every malformed entry emits a DEBUG-level log mentioning
    the offending entry's type.
    """
    from refchecker.core.identity_resolver import IdentityResolver

    resolver = IdentityResolver()
    cited = {'title': 'A Real Paper', 'authors': ['Alice'], 'year': 2023}

    # Mix one good dict candidate with three malformed entries
    # (int, string, None) — only the dict should be evaluated.
    candidates = [
        42,                                     # int — malformed
        'not a candidate dict',                # str — malformed
        None,                                  # None — malformed
        {'title': 'Different Paper', 'authors': ['Bob']},  # valid
    ]

    with caplog.at_level(
        logging.DEBUG, logger='refchecker.core.identity_resolver',
    ):
        result = resolver.resolve(cited, candidates)

    # The resolver should still return a result (or None) without
    # raising — the malformed entries are skipped, not fatal.
    assert result is None or isinstance(result, tuple)

    # Three DEBUG messages should have fired, one per malformed entry.
    debug_msgs = [
        rec.message for rec in caplog.records
        if 'malformed entry' in rec.message
    ]
    assert len(debug_msgs) == 3, (
        f"F-09 regression: expected 3 'malformed entry' DEBUG logs "
        f"(one per non-tuple/non-dict candidate); got {len(debug_msgs)}: "
        f"{debug_msgs}"
    )
    # Each log should mention the type of the offending entry.
    assert any('int' in msg for msg in debug_msgs)
    assert any('str' in msg for msg in debug_msgs)
    assert any('NoneType' in msg for msg in debug_msgs)


# ═════════════════════════════════════════════════════════════════════
# F-11: _get_latest_arxiv_version_number returns "error" on fetch fail
# ═════════════════════════════════════════════════════════════════════


def test_f11_get_latest_arxiv_version_returns_error_sentinel_on_fetch_failure(monkeypatch):
    """When the ArXiv abs-page fetch fails (network error), the helper
    must return the string sentinel ``"error"`` instead of ``None`` so
    callers can tell apart "ArXiv HTML unreachable" from "ArXiv
    confirmed this paper has only one version".
    """
    from refchecker.checkers.semantic_scholar import NonArxivReferenceChecker
    from refchecker.utils import arxiv_rate_limiter

    checker = NonArxivReferenceChecker()

    # Patch arxiv_cached_get to return None (matches both "404 cached"
    # and "network exception" paths). To force the F-11 sentinel branch,
    # we also need the cache to report no entry for this URL.
    test_url = f"{checker.arxiv_abs_url}/9999.99999"

    monkeypatch.setattr(
        'refchecker.checkers.semantic_scholar.arxiv_cached_get',
        lambda url, timeout=None: None,
    )
    # Ensure the cache has no entry (simulates the network-exception
    # branch, which doesn't cache).
    arxiv_rate_limiter._arxiv_cache._cache.pop(test_url, None)

    result = checker._get_latest_arxiv_version_number('9999.99999')

    assert result == 'error', (
        "F-11 regression: _get_latest_arxiv_version_number should "
        "return the 'error' sentinel when the ArXiv HTML fetch fails "
        f"(no cache entry); got {result!r}"
    )


def test_f11_check_arxiv_version_update_handles_error_sentinel():
    """The caller ``_check_arxiv_version_update`` must recognize the
    new ``"error"`` sentinel and return ``(errors, None)`` without
    raising a TypeError (which would happen if the original
    ``latest_version_num <= 1`` comparison fired against a string).
    """
    from refchecker.checkers.semantic_scholar import NonArxivReferenceChecker

    checker = NonArxivReferenceChecker()

    reference = {
        'url': 'https://arxiv.org/abs/9999.99999',
        'title': 'Some Paper',
    }
    paper_data = {'title': 'Some Paper', 'authors': []}
    errors = [{'error_type': 'title', 'error_details': 'mismatch'}]

    with patch.object(
        NonArxivReferenceChecker,
        '_get_latest_arxiv_version_number',
        return_value='error',
    ):
        result_errors, matched_version = checker._check_arxiv_version_update(
            reference, paper_data, '9999.99999', errors,
        )

    # The fetch-failure case should be indistinguishable from the
    # single-version case at the caller level — errors unchanged,
    # matched_version is None — but a DEBUG log should fire (we don't
    # assert on it here; F-09 covers logger-presence patterns).
    assert matched_version is None
    assert result_errors == errors


def test_i2_ss_first_identity_rejection_falls_through_to_fanout():
    class MatchingChecker:
        def verify_reference(self, reference):
            return (
                {
                    'title': reference['title'],
                    'authors': [{'name': name} for name in reference['authors']],
                    'year': reference['year'],
                    'venue': reference.get('venue'),
                },
                [],
                'https://doi.org/10.5555/matching-paper',
            )

    checker = _make_minimal_checker()
    checker.semantic_scholar = _CompleteButMismatchedChecker()
    checker.crossref = MatchingChecker()

    reference = {
        'title': 'A Wholly Unrelated Title About Quantum Computing',
        'authors': ['Alice Quantum', 'Bob Quantum'],
        'year': 2024,
        'venue': 'Nature',
    }

    result, incomplete = checker._verify_non_arxiv_parallel(reference, [], [])

    assert result[0]['title'] == reference['title']
    assert incomplete == {}
    assert checker._identity_rejected_count == 1

import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from unittest.mock import patch

import pytest
import requests

from refchecker.checkers.enhanced_hybrid_checker import EnhancedHybridReferenceChecker
from refchecker.checkers.semantic_scholar import NonArxivReferenceChecker


class MockResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.headers = {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture
def semantic_scholar_checker():
    checker = NonArxivReferenceChecker()
    checker.max_retries = 1
    checker.request_delay = 0.001
    checker.max_wait_seconds = 0.001
    return checker


@pytest.fixture
def hybrid_checker():
    with patch.object(EnhancedHybridReferenceChecker, "_initialize_checker", return_value=None):
        checker = EnhancedHybridReferenceChecker()
    checker.local_db = None
    checker.local_db_checkers = []
    checker.semantic_scholar = None
    checker.arxiv_citation = None
    checker.openreview = None
    return checker


def test_concurrent_429_does_not_pollute_other_threads(semantic_scholar_checker):
    from refchecker.core.identity_resolver import get_default_resolver

    # Prime the module-level default resolver before the threaded work.
    # First call lazy-loads the RapidFuzz import path inside _evaluate_candidate;
    # we don't want that one-time cost to show up inside the concurrent
    # mock loop (it would inflate per-thread latency and could hide pollution).
    get_default_resolver()
    worker_state = threading.local()
    paper = {
        "paperId": "s2-fast",
        "title": "A Reliable Paper",
        "authors": [{"name": "Jane Zed"}],
        "year": 2024,
        "venue": "ReliableConf",
        "externalIds": {"DOI": "10.5555/reliable.1"},
        "url": "https://example.org/reliable",
    }
    reference = {
        "title": "A Reliable Paper",
        "authors": ["Jane Zed"],
        "year": 2024,
        "venue": "ReliableConf",
    }

    def fake_get(_session, _url, **_kwargs):
        if worker_state.index < 10:
            return MockResponse(429)
        return MockResponse(200, {"data": [paper]})

    def run_one(index):
        worker_state.index = index
        return index, semantic_scholar_checker.verify_reference(reference)

    with (
        patch.object(requests.Session, "get", fake_get),
        patch("refchecker.checkers.semantic_scholar.time.sleep", return_value=None),
        patch("refchecker.checkers.semantic_scholar.random.uniform", return_value=0),
        ThreadPoolExecutor(max_workers=20) as pool,
    ):
        results = [future.result() for future in [pool.submit(run_one, i) for i in range(20)]]

    def failure_text(errors):
        return " ".join(str(error.get("error_details", "")) for error in errors).lower().replace("_", " ")

    success_results = [result for index, result in results if index >= 10]
    rate_limited_results = [result for index, result in results if index < 10]

    assert all(result[0] is not None and "rate limit" not in failure_text(result[1]) for result in success_results)
    assert all("rate" in failure_text(result[1]) and "limit" in failure_text(result[1]) for result in rate_limited_results)


def test_session_is_thread_local(semantic_scholar_checker):
    barrier = threading.Barrier(5)
    retained_sessions = []
    retained_lock = threading.Lock()

    def capture_session_id():
        session = semantic_scholar_checker._session
        with retained_lock:
            retained_sessions.append(session)
        barrier.wait(timeout=2)
        return id(session)

    with ThreadPoolExecutor(max_workers=5) as pool:
        session_ids = [future.result() for future in [pool.submit(capture_session_id) for _ in range(5)]]

    assert len(set(session_ids)) == 5


def test_fallback_cancels_pending_futures_on_first_acceptable(hybrid_checker):
    from refchecker.core.identity_resolver import get_default_resolver

    # Prime the module-level default resolver (see sister test). First-call
    # lazy imports must not count toward the < 0.5 s wall-clock budget below,
    # otherwise the timing assert could flake on cold cache.
    get_default_resolver()
    release_slow_sources = threading.Event()
    completed_slow_sources = []
    completion_lock = threading.Lock()
    cancel_calls = []
    original_cancel = Future.cancel

    class FastChecker:
        def verify_reference(self, reference):
            time.sleep(0.05)
            return (
                {
                    "title": reference["title"],
                    "authors": [{"name": "Jane Zed"}],
                    "year": reference["year"],
                    "externalIds": {"DOI": reference["doi"]},
                    "url": "https://doi.org/10.5555/fast.1",
                },
                [],
                "https://doi.org/10.5555/fast.1",
            )

    class SlowChecker:
        def __init__(self, name):
            self.name = name

        def verify_reference(self, _reference):
            release_slow_sources.wait(timeout=3)
            with completion_lock:
                completed_slow_sources.append(self.name)
            return None, [], None

    def spy_cancel(self):
        cancel_calls.append(self)
        return original_cancel(self)

    hybrid_checker.crossref = SlowChecker("crossref")
    hybrid_checker.openalex = FastChecker()
    hybrid_checker.dblp = SlowChecker("dblp")
    hybrid_checker.acl_anthology = SlowChecker("acl_anthology")
    hybrid_checker.cn_papers = SlowChecker("cn_papers")

    reference = {
        "title": "A Fast Accepted Paper",
        "authors": ["Jane Zed"],
        "year": 2024,
        "venue": "FastConf",
        "doi": "10.5555/fast.1",
    }

    try:
        with patch.object(Future, "cancel", spy_cancel):
            started = time.perf_counter()
            verified_data, errors, url = hybrid_checker.verify_reference(reference)
            elapsed = time.perf_counter() - started

        assert verified_data["externalIds"]["DOI"] == reference["doi"]
        assert errors == []
        assert url == "https://doi.org/10.5555/fast.1"
        # Wall-clock budget: the fast checker sleeps 50 ms; slow ones wait up to 3 s.
        # Anything under 500 ms proves we stopped waiting on slow futures once the
        # first acceptable result arrived. Raise this ceiling (e.g. to 1.0) if CI
        # runners ever flake here — the structural check below (cancel_calls +
        # completed_slow_sources) is the real correctness guarantee.
        assert elapsed < 0.5
        assert cancel_calls
        assert completed_slow_sources == []
        # Counter semantics regression guard (cb20e72): the fan-out
        # winner triggered an early-exit before the slow checkers could
        # complete. The previous "count cancel-success" semantics would
        # leave this at 0 (the slow futures were already running so
        # Future.cancel() returned False); the new "count early-exit
        # events" semantics increments by 1 per orchestration call that
        # short-circuited. Anchor that here.
        assert hybrid_checker._fanout_cancelled_count == 1, (
            "Fan-out winner short-circuit fired (the fast checker won, "
            "slow ones never completed) but _fanout_cancelled_count "
            "did not increment by exactly 1; counter semantics may "
            "have regressed back to cancel-success counting"
        )
    finally:
        release_slow_sources.set()

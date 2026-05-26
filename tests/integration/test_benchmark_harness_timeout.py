"""Regression: the benchmark harness must not let a single hung ref
poison the whole p50/p95/p99 statistic.

Background
----------
On 2026-05-26 a live-network benchmark rerun saw ``lecun2015deep`` take
107 s on its own because of transient network noise. The single outlier
dragged p95 from a representative 15.6 s up to 88.4 s, making the report
useless as a regression point.

The harness now wraps every ``verify_reference`` call in a one-shot
``ThreadPoolExecutor`` with a configurable ``--per-ref-timeout`` (default
60 s). A ref that exceeds the timeout is marked ``status="harness_timeout"``
and excluded from p50/p95/p99 alongside ``skipped`` and ``failed``. It
still shows up in the slowest-refs table so debugging stays possible.

This test pins:
  * A blocking ref gets ``status="harness_timeout"`` within the timeout window.
  * The harness_timeout ref is NOT in the latency distribution.
  * Other refs in the same run are unaffected (the timeout is per-ref, not
    a session-wide kill-switch).
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"

# Mirror the import shim from the sibling immutability tests: the
# benchmark module lives under the repo root, not under ``src``.
for path in (str(REPO_ROOT), str(SRC_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)


def _make_fixture(tmp_path: Path, keys: List[str]) -> Path:
    """Write a minimal valid-BibTeX fixture with ``keys`` entries."""
    lines = []
    for key in keys:
        lines.append(f"@article{{{key},")
        lines.append(f"  title = {{Stub paper {key}}},")
        lines.append(f"  author = {{Doe, Jane}},")
        lines.append(f"  year = {{2024}},")
        lines.append(f"}}")
        lines.append("")
    fixture = tmp_path / "stub_refs.bib"
    fixture.write_text("\n".join(lines), encoding="utf-8")
    return fixture


class _MixedSpeedChecker:
    """Stub checker: ``verify_reference`` returns instantly for keys
    containing ``"fast"`` and blocks until ``release`` is set for any
    other key. Lets us exercise the per-ref-timeout path without any
    real network or thread-pool magic on the underlying checker.
    """

    api_stats: Dict[str, Dict[str, int]] = {
        "semantic_scholar": {"success": 0, "failure": 0, "throttled": 0},
    }

    def __init__(self, release: threading.Event):
        self._release = release
        self._api_retry_sleep_time = 0.0

    def verify_reference(self, ref: Dict[str, Any]) -> Tuple[
        Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]
    ]:
        key = (ref.get("bibtex_key") or "").lower()
        if "fast" in key:
            return (
                {"title": ref.get("title", ""), "_matched_checker": "semantic_scholar"},
                [],
                "https://example.com/fast",
            )
        # Slow path: block until the test releases the event OR until
        # the harness times us out (whichever comes first). Five seconds
        # is comfortably longer than the test's 0.4 s timeout but short
        # enough that a misconfigured test doesn't hang CI for minutes.
        self._release.wait(timeout=5.0)
        return (
            {"title": ref.get("title", ""), "_matched_checker": "semantic_scholar"},
            [],
            "https://example.com/slow",
        )

    def get_orchestrator_stats(self) -> Dict[str, int]:
        return {"fanout_cancelled_count": 0, "identity_rejected_count": 0}


@pytest.fixture
def bench_module():
    import benchmarks.verify_reference_baseline as module

    return module


def test_per_ref_timeout_marks_status_and_excludes_from_latency(
    bench_module, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = _make_fixture(tmp_path, ["fast_one", "slow_one", "fast_two"])
    release = threading.Event()
    stub_checker = _MixedSpeedChecker(release)

    # Ensure SS key check passes; skip the live proxy preflight so we
    # don't depend on the test machine's HTTP_PROXY environment.
    monkeypatch.setenv("SEMANTIC_SCHOLAR_API_KEY", "stub-test-key")
    monkeypatch.setattr(bench_module, "build_checker", lambda *a, **k: stub_checker)

    report = tmp_path / "report.md"
    json_path = tmp_path / "report.json"

    try:
        with patch.object(bench_module.sys, "exit", side_effect=SystemExit):
            exit_code = bench_module.main([
                "--profile", "diagnostic",
                "--fixture", str(fixture),
                "--report", str(report),
                "--json", str(json_path),
                "--skip-network-preflight",
                "--per-ref-timeout", "0.4",
            ])
    finally:
        release.set()  # unblock the still-running slow worker

    assert exit_code in (0, 2), f"unexpected exit code {exit_code}"
    payload = json.loads(json_path.read_text(encoding="utf-8"))

    by_key = {r["key"]: r for r in payload["results"]}
    assert by_key["fast_one"]["status"] == "verified"
    assert by_key["fast_two"]["status"] == "verified"
    assert by_key["slow_one"]["status"] == "harness_timeout", (
        f"slow ref should hit per-ref timeout; got {by_key['slow_one']}"
    )

    # The harness_timeout ref must not corrupt the latency stats. With
    # the two fast refs both at <100 ms and the slow ref at >=400 ms,
    # if it were included p95 would jump >400 ms; excluding it the
    # p95 stays in the fast-ref band.
    completed = [
        r for r in payload["results"] if r["status"] not in ("harness_timeout", "skipped", "failed")
    ]
    assert len(completed) == 2, (
        f"expected 2 verified refs in the latency stats, got {len(completed)}"
    )
    assert all(r["elapsed_ms"] < 200 for r in completed), (
        "fast refs should each verify well under the per-ref timeout"
    )
    assert payload["summary"]["p95_ms"] < 200, (
        "p95 should be drawn from the two fast refs, not from the timed-out one; "
        f"got {payload['summary']['p95_ms']}"
    )

    # Slow ref's elapsed time is whatever the harness measured before
    # giving up; it should be close to the per-ref-timeout, definitely
    # not the 5 s block ceiling.
    assert by_key["slow_one"]["elapsed_ms"] < 2000, (
        "harness timeout should fire near the configured budget, not the "
        "underlying worker's natural block ceiling"
    )

    # Smoke-check that the error summary mentions the harness timeout
    # so the user can diagnose what happened from the JSON alone.
    assert "harness_timeout" in by_key["slow_one"]["error_summary"]

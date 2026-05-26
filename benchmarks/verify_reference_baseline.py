#!/usr/bin/env python3
"""End-to-end verify_reference latency baseline for RefChecker."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse


# Statuses that are NOT real verification outcomes — they signal that the
# harness or infrastructure gave up. Excluded from p50/p95/p99 latency stats
# because including a 60-second harness timeout (or a network-timeout-skipped
# ref) corrupts the picture of normal-case latency.
_NON_COMPLETE_STATUSES = {"skipped", "failed", "harness_timeout"}


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
HEALTH_FIXTURE = ROOT / "tests" / "data" / "benchmark_health_refs.bib"
DIAGNOSTIC_FIXTURE = ROOT / "tests" / "data" / "benchmark_refs.bib"
DEFAULT_FIXTURE = HEALTH_FIXTURE
DEFAULT_REPORT = ROOT / "docs" / "perf-baseline.md"
DEFAULT_JSON = ROOT / "docs" / "perf-baseline.json"
DIAGNOSTIC_REPORT = ROOT / "docs" / "perf-diagnostic.md"
DIAGNOSTIC_JSON = ROOT / "docs" / "perf-diagnostic.json"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from refchecker.checkers.enhanced_hybrid_checker import EnhancedHybridReferenceChecker
from refchecker.utils.bibtex_parser import parse_bibtex_references


@dataclass
class RefResult:
    index: int
    key: str
    title: str
    elapsed_ms: float
    status: str
    source: str
    fast_exit: bool
    url: Optional[str]
    error_summary: str
    attempted_sources: List[str]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_references(path: Path) -> List[Dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    refs = parse_bibtex_references(text)
    for index, ref in enumerate(refs, start=1):
        ref["_benchmark_index"] = index
    return refs


def has_arxiv_id(ref: Dict[str, Any]) -> bool:
    haystack = " ".join(
        str(ref.get(field) or "")
        for field in ("url", "doi", "journal", "venue", "raw_text")
    ).lower()
    return "arxiv.org" in haystack or "arxiv:" in haystack


def has_source_that_avoids_ss(ref: Dict[str, Any]) -> bool:
    url = str(ref.get("url") or "").lower()
    return bool(ref.get("doi")) or has_arxiv_id(ref) or "aclanthology.org" in url or "openreview.net" in url


def refs_requiring_semantic_scholar(refs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [ref for ref in refs if not has_source_that_avoids_ss(ref)]


def dead_proxy_from_env() -> Optional[str]:
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy", "all_proxy"):
        value = os.getenv(name)
        if not value:
            continue
        parsed = urlparse(value)
        host = (parsed.hostname or "").lower()
        port = parsed.port
        if host in {"127.0.0.1", "localhost"} and port == 9:
            return f"{name} points at {host}:{port}"
    return None


def snapshot_api_counts(checker: EnhancedHybridReferenceChecker) -> Dict[str, tuple[int, int, int]]:
    return {
        name: (
            int(stats.get("success", 0)),
            int(stats.get("failure", 0)),
            int(stats.get("throttled", 0)),
        )
        for name, stats in checker.api_stats.items()
    }


def changed_sources(
    before: Dict[str, tuple[int, int, int]],
    after: Dict[str, tuple[int, int, int]],
) -> List[str]:
    sources = []
    for name in sorted(set(before) | set(after)):
        if before.get(name, (0, 0, 0)) != after.get(name, (0, 0, 0)):
            sources.append(name)
    return sources


def flatten_errors(errors: List[Dict[str, Any]]) -> str:
    parts = []
    for error in errors or []:
        detail = (
            error.get("error_details")
            or error.get("warning_details")
            or error.get("info_details")
            or error.get("failure_reason")
            or ""
        )
        error_type = error.get("error_type") or error.get("warning_type") or error.get("info_type") or "note"
        if detail:
            parts.append(f"{error_type}: {' '.join(str(detail).split())}")
        else:
            parts.append(str(error_type))
    return "; ".join(parts)[:500]


def is_infrastructure_timeout(errors: List[Dict[str, Any]]) -> bool:
    text = flatten_errors(errors).lower()
    timeout_markers = (
        "request timed out",
        "timed out",
        "timeout",
        "rate limited",
        "temporarily unavailable",
        "all available checkers failed",
    )
    return any(marker in text for marker in timeout_markers)


def infer_source(verified_data: Optional[Dict[str, Any]], url: Optional[str], attempted: List[str]) -> str:
    if isinstance(verified_data, dict):
        source = verified_data.get("_matched_checker")
        if source:
            return str(source)
    url_text = (url or "").lower()
    if "arxiv.org" in url_text:
        return "arxiv_citation"
    if "doi.org" in url_text:
        return "doi"
    if "aclanthology.org" in url_text:
        return "acl_anthology"
    if attempted:
        return attempted[-1]
    return "none"


def percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * (pct / 100.0)
    lower = int(rank)
    upper = min(lower + 1, len(ordered) - 1)
    weight = rank - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def fmt_ms(value: float) -> str:
    return f"{value:,.1f} ms"


def fmt_seconds(value: float) -> str:
    return f"{value:,.2f} s"


def histogram(values: List[float], buckets: int = 10) -> List[str]:
    if not values:
        return ["(no successful timings)"]
    lo = min(values)
    hi = max(values)
    if lo == hi:
        return [f"{fmt_ms(lo)} | {'#' * len(values)} {len(values)}"]
    width = (hi - lo) / buckets
    counts = [0] * buckets
    for value in values:
        idx = min(int((value - lo) / width), buckets - 1)
        counts[idx] += 1
    lines = []
    max_count = max(counts) or 1
    for idx, count in enumerate(counts):
        start = lo + width * idx
        end = lo + width * (idx + 1)
        bar = "#" * max(1, round((count / max_count) * 32)) if count else ""
        lines.append(f"{fmt_ms(start)} - {fmt_ms(end)} | {bar} {count}")
    return lines


def source_breakdown(results: List[RefResult]) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[float]] = defaultdict(list)
    for result in results:
        grouped[result.source].append(result.elapsed_ms)
    return {
        source: {
            "count": len(latencies),
            "median_ms": statistics.median(latencies),
        }
        for source, latencies in sorted(grouped.items())
    }


def make_report(
    metadata: Dict[str, Any],
    results: List[RefResult],
    infrastructure_failure: Optional[str] = None,
    orchestrator_stats: Optional[Dict[str, int]] = None,
    api_timing: Optional[Dict[str, Dict[str, float]]] = None,
) -> str:
    complete_latencies = [r.elapsed_ms for r in results if r.status not in _NON_COMPLETE_STATUSES]
    status_counts = Counter(r.status for r in results)
    sources = source_breakdown(results)
    slowest = sorted(results, key=lambda r: r.elapsed_ms, reverse=True)[:5]
    fast_exit_count = sum(1 for r in results if r.fast_exit)
    total_references = len(results) if results else int(metadata.get("entry_count", 0))

    lines = [
        "# RefChecker verify_reference performance baseline",
        "",
        "## Run metadata",
        f"- Profile: {metadata['profile']}",
        f"- Generated: {metadata['generated_at']}",
        f"- Fixture: `{metadata['fixture_path']}`",
        f"- Fixture entries: {metadata['entry_count']}",
        f"- Fixture sha256: `{metadata['fixture_sha256']}`",
        f"- Semantic Scholar key present: {metadata['semantic_scholar_key_present']}",
        f"- Cache state: {metadata['cache_state']}",
        f"- Cache directory: `{metadata['cache_dir']}`",
        f"- Fast-exit heuristic threshold: {metadata['fast_exit_threshold_ms']} ms",
        f"- Per-ref harness timeout: {metadata.get('per_ref_timeout_seconds', 60.0)} s (excluded from p50/p95/p99 on timeout)",
    ]
    if infrastructure_failure:
        lines.append(f"- Infrastructure status: {infrastructure_failure}")

    lines.extend(
        [
            "",
            "## Summary stats",
            "| Metric | Value |",
            "|---|---:|",
            f"| Total references | {total_references} |",
            f"| Completed references | {len(complete_latencies)} |",
            f"| Total wall-clock | {fmt_seconds(metadata['total_wall_seconds'])} |",
            f"| p50 latency | {fmt_ms(percentile(complete_latencies, 50))} |",
            f"| p95 latency | {fmt_ms(percentile(complete_latencies, 95))} |",
            f"| p99 latency | {fmt_ms(percentile(complete_latencies, 99))} |",
            f"| Fast-exit heuristic hits | {fast_exit_count} |",
            "",
            "## Status breakdown",
            "| Status | Count |",
            "|---|---:|",
        ]
    )
    for status, count in sorted(status_counts.items()):
        lines.append(f"| {status} | {count} |")

    lines.extend(["", "## Per-source breakdown", "| Source | Count | Median latency |", "|---|---:|---:|"])
    for source, stats in sources.items():
        lines.append(f"| {source} | {stats['count']} | {fmt_ms(stats['median_ms'])} |")

    lines.extend(["", "## Histogram", "```text", *histogram(complete_latencies), "```"])

    if orchestrator_stats:
        lines.extend(
            [
                "",
                "## Orchestrator observability",
                "| Counter | Value | Reading |",
                "|---|---:|---|",
                (
                    f"| fanout_cancelled_count | {orchestrator_stats.get('fanout_cancelled_count', 0)} "
                    f"| Fan-out orchestration calls that early-returned before "
                    f"waiting on all submitted futures (I9 + non-arxiv winner short-circuit). |"
                ),
                (
                    f"| identity_rejected_count | {orchestrator_stats.get('identity_rejected_count', 0)} "
                    f"| Complete-data candidates rejected by the IdentityResolver - "
                    f"wrong-paper risk caught by the gate. |"
                ),
                (
                    f"| api_retry_sleep_seconds | {orchestrator_stats.get('api_retry_sleep_seconds', 0):.2f} "
                    f"| Cumulative time spent in Phase 2 retry sleeps "
                    f"(I3 capped this from 1+3 retries to 1; counter is the proof of how much remained). |"
                ),
            ]
        )

    if api_timing:
        # Sort APIs by total_seconds descending so the biggest wall-clock
        # consumer is at the top. Drop APIs that were never invoked
        # (total_seconds == 0) — they just add noise.
        active_timing = {
            api: stats for api, stats in api_timing.items() if stats.get('total_seconds', 0) > 0
        }
        if active_timing:
            sorted_apis = sorted(
                active_timing.items(),
                key=lambda kv: -kv[1].get('total_seconds', 0),
            )
            wall_clock = max(metadata.get('total_wall_seconds') or 0.0, 1e-9)
            lines.extend(
                [
                    "",
                    "## Per-API timing breakdown",
                    "Cumulative wall-clock spent inside each checker across all refs. "
                    "Sum can exceed total wall-clock because the fan-out runs multiple "
                    "checkers in parallel per ref — what matters is which API takes the "
                    "longest individual share.",
                    "",
                    "| API | Total time | % of run | Semaphore wait |",
                    "|---|---:|---:|---:|",
                ]
            )
            for api, stats in sorted_apis:
                total = stats.get('total_seconds', 0.0)
                sem = stats.get('sem_wait_seconds', 0.0)
                pct = 100.0 * total / wall_clock
                lines.append(
                    f"| {api} | {fmt_seconds(total)} | {pct:.1f}% | {fmt_seconds(sem)} |"
                )

    lines.extend(
        [
            "",
            "## Top 5 slowest individual refs",
            "| # | Key | Status | Source | Latency | Fast exit | Error summary |",
            "|---:|---|---|---|---:|---|---|",
        ]
    )
    for result in slowest:
        error_summary = result.error_summary.replace("|", "\\|") or "-"
        lines.append(
            f"| {result.index} | `{result.key}` | {result.status} | {result.source} | "
            f"{fmt_ms(result.elapsed_ms)} | {str(result.fast_exit).lower()} | {error_summary} |"
        )

    lines.extend(
        [
            "",
            "## Reproducing",
            "```powershell",
            "cd E:\\CodeStudy\\AI-Illusion\\refchecker-src",
            metadata["reproduce_command"],
            "```",
        ]
    )
    return "\n".join(lines) + "\n"


def write_outputs(
    args: argparse.Namespace,
    metadata: Dict[str, Any],
    results: List[RefResult],
    infrastructure_failure: Optional[str] = None,
    orchestrator_stats: Optional[Dict[str, int]] = None,
    api_timing: Optional[Dict[str, Dict[str, float]]] = None,
) -> None:
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        make_report(metadata, results, infrastructure_failure, orchestrator_stats, api_timing),
        encoding="utf-8",
    )
    payload = {
        "metadata": metadata,
        "infrastructure_failure": infrastructure_failure,
        "summary": {
            "p50_ms": percentile([r.elapsed_ms for r in results if r.status not in _NON_COMPLETE_STATUSES], 50),
            "p95_ms": percentile([r.elapsed_ms for r in results if r.status not in _NON_COMPLETE_STATUSES], 95),
            "p99_ms": percentile([r.elapsed_ms for r in results if r.status not in _NON_COMPLETE_STATUSES], 99),
            "status_counts": dict(Counter(r.status for r in results)),
            "source_breakdown": source_breakdown(results),
        },
        "orchestrator_stats": orchestrator_stats or {},
        "api_timing": api_timing or {},
        "results": [asdict(result) for result in results],
    }
    args.json.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def build_checker(args: argparse.Namespace, ss_api_key: Optional[str], cache_dir: Path) -> EnhancedHybridReferenceChecker:
    return EnhancedHybridReferenceChecker(
        semantic_scholar_api_key=ss_api_key,
        contact_email=os.getenv("REFCHECKER_CONTACT_EMAIL"),
        cache_dir=str(cache_dir),
    )


def run_benchmark(args: argparse.Namespace) -> int:
    refs = load_references(args.fixture)
    if args.max_refs:
        refs = refs[: args.max_refs]

    ss_api_key = os.getenv("SEMANTIC_SCHOLAR_API_KEY") or None
    ss_required = refs_requiring_semantic_scholar(refs)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    cache_dir = args.cache_dir
    temp_cache = None
    if cache_dir is None:
        if args.cache_state == "cold":
            temp_cache = tempfile.TemporaryDirectory(prefix="refchecker-bench-cold-")
            cache_dir = Path(temp_cache.name)
        else:
            cache_dir = Path(tempfile.gettempdir()) / "refchecker-benchmark-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    metadata = {
        "generated_at": generated_at,
        "fixture_path": str(args.fixture),
        "fixture_sha256": sha256_file(args.fixture),
        "entry_count": len(refs),
        "profile": args.profile,
        "semantic_scholar_key_present": bool(ss_api_key),
        "cache_state": args.cache_state,
        "cache_dir": str(cache_dir),
        "fast_exit_threshold_ms": args.fast_exit_threshold_ms,
        "per_ref_timeout_seconds": args.per_ref_timeout,
        "total_wall_seconds": 0.0,
        "reproduce_command": args.reproduce_command,
    }

    proxy_failure = None if args.skip_network_preflight else dead_proxy_from_env()
    if proxy_failure:
        infrastructure_failure = (
            f"Network preflight failed: {proxy_failure}; configure a reachable proxy "
            "or unset HTTP(S)_PROXY before running the baseline."
        )
        write_outputs(args, metadata, [], infrastructure_failure)
        print(infrastructure_failure)
        if temp_cache:
            temp_cache.cleanup()
        return 2

    if ss_required and not ss_api_key and not args.allow_public_semantic_scholar:
        infrastructure_failure = (
            "Semantic Scholar key missing; set SEMANTIC_SCHOLAR_API_KEY or rerun "
            "with --allow-public-semantic-scholar for a best-effort public-API run."
        )
        write_outputs(args, metadata, [], infrastructure_failure)
        print(infrastructure_failure)
        if temp_cache:
            temp_cache.cleanup()
        return 2

    checker = build_checker(args, ss_api_key, cache_dir)
    results: List[RefResult] = []
    infrastructure_failure = None
    batch_start = time.perf_counter()

    for index, ref in enumerate(refs, start=1):
        before = snapshot_api_counts(checker)
        retry_sleep_before = getattr(checker, "_api_retry_sleep_time", 0.0)
        ref_start = time.perf_counter()
        verified_data = None
        errors: List[Dict[str, Any]] = []
        url = None
        status = "failed"

        # Run verify_reference inside a one-shot ThreadPoolExecutor so a
        # single ref blocked by network noise cannot poison the whole p95
        # measurement. ``--per-ref-timeout`` (default 60 s) is generous
        # enough not to truncate normal slow refs (multi-version arXiv
        # walks, throttled fan-outs) but tight enough to catch true
        # infrastructure outliers like the 107 s lecun2015deep call from
        # 2026-05-26's noisy bench.
        #
        # When a ref times out, the worker thread keeps running in the
        # background (Python has no safe way to kill a thread mid-HTTP);
        # the pool is shut down with wait=False so the harness moves on
        # immediately. The thread will release once the underlying socket
        # times out or the process exits.
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"BenchRef-{index}")
        try:
            future = pool.submit(checker.verify_reference, ref)
            try:
                verified_data, errors, url = future.result(timeout=args.per_ref_timeout)
                if verified_data is not None:
                    status = "verified"
                elif is_infrastructure_timeout(errors):
                    status = "skipped"
                else:
                    status = "unverified"
            except FuturesTimeoutError:
                errors = [{
                    "error_type": "harness_timeout",
                    "error_details": (
                        f"verify_reference exceeded --per-ref-timeout "
                        f"({args.per_ref_timeout}s); excluded from p50/p95/p99"
                    ),
                }]
                status = "harness_timeout"
            except Exception as exc:
                errors = [{"error_type": "exception", "error_details": f"{type(exc).__name__}: {exc}"}]
                status = "failed"
        finally:
            pool.shutdown(wait=False)
        elapsed_ms = (time.perf_counter() - ref_start) * 1000.0
        after = snapshot_api_counts(checker)
        attempted = changed_sources(before, after)
        source = infer_source(verified_data, url, attempted)
        retry_sleep_delta_ms = (getattr(checker, "_api_retry_sleep_time", 0.0) - retry_sleep_before) * 1000.0
        fast_exit = (
            status == "verified"
            and source != "none"
            and elapsed_ms <= args.fast_exit_threshold_ms
            and retry_sleep_delta_ms < 1.0
        )
        results.append(
            RefResult(
                index=index,
                key=str(ref.get("bibtex_key") or f"ref-{index}"),
                title=str(ref.get("title") or "")[:160],
                elapsed_ms=elapsed_ms,
                status=status,
                source=source,
                fast_exit=fast_exit,
                url=url,
                error_summary=flatten_errors(errors),
                attempted_sources=attempted,
            )
        )

    metadata["total_wall_seconds"] = time.perf_counter() - batch_start
    if any(result.status in _NON_COMPLETE_STATUSES for result in results):
        infrastructure_failure = "one or more references skipped/failed due infrastructure or exception"

    # Snapshot orchestrator-level counters after all refs complete so the
    # report can quantify how often the parallel fan-out actually early-exited
    # and how often the IdentityResolver gate rejected a complete candidate.
    orchestrator_stats: Optional[Dict[str, int]] = None
    if hasattr(checker, "get_orchestrator_stats"):
        try:
            orchestrator_stats = checker.get_orchestrator_stats()
        except Exception as exc:  # pragma: no cover - defensive
            print(f"warning: get_orchestrator_stats raised {exc!r}", file=sys.stderr)
            orchestrator_stats = None

    # Per-API timing breakdown - surfaces which checker consumed the
    # wall-clock budget. Future perf work can pinpoint targets directly
    # instead of inferring from attempted_sources + per-ref elapsed_ms.
    api_timing: Optional[Dict[str, Dict[str, float]]] = None
    if hasattr(checker, "get_api_timing_breakdown"):
        try:
            api_timing = checker.get_api_timing_breakdown()
        except Exception as exc:  # pragma: no cover - defensive
            print(f"warning: get_api_timing_breakdown raised {exc!r}", file=sys.stderr)
            api_timing = None

    write_outputs(args, metadata, results, infrastructure_failure, orchestrator_stats, api_timing)
    print(
        "Benchmark complete: "
        f"{len(results)} refs, p50={fmt_ms(percentile([r.elapsed_ms for r in results if r.status not in _NON_COMPLETE_STATUSES], 50))}, "
        f"p95={fmt_ms(percentile([r.elapsed_ms for r in results if r.status not in _NON_COMPLETE_STATUSES], 95))}, "
        f"report={args.report}"
    )
    if temp_cache:
        temp_cache.cleanup()
    return 2 if infrastructure_failure else 0


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a reproducible verify_reference latency baseline and write markdown/json reports."
    )
    parser.add_argument(
        "--profile",
        choices=("health", "diagnostic"),
        default="health",
        help="health is the default under-5-minute regression run; diagnostic keeps the full slow-tail fixture.",
    )
    parser.add_argument("--fixture", type=Path, default=None, help="BibTeX fixture to benchmark.")
    parser.add_argument("--report", type=Path, default=None, help="Markdown report output path.")
    parser.add_argument("--json", type=Path, default=None, help="JSON sidecar output path.")
    parser.add_argument("--cache-state", choices=("warm", "cold"), default="warm", help="Cache state label and behavior.")
    parser.add_argument("--cache-dir", type=Path, default=None, help="Optional API cache directory.")
    parser.add_argument("--max-refs", type=int, default=None, help="Limit references for smoke testing.")
    parser.add_argument(
        "--fast-exit-threshold-ms",
        type=float,
        default=3000.0,
        help="Heuristic threshold for marking fast-exit references.",
    )
    parser.add_argument(
        "--allow-public-semantic-scholar",
        action="store_true",
        help="Run weak-ID references without SEMANTIC_SCHOLAR_API_KEY using the public SS endpoint.",
    )
    parser.add_argument(
        "--skip-network-preflight",
        action="store_true",
        help="Skip the quick proxy sanity check and attempt live network calls anyway.",
    )
    parser.add_argument(
        "--per-ref-timeout",
        type=float,
        default=60.0,
        help=(
            "Per-reference hard wall-clock timeout in seconds. A ref that "
            "exceeds this is marked status=harness_timeout and excluded "
            "from p50/p95/p99 (still listed in the slowest-refs table). "
            "Set generously enough to not truncate normal slow refs but "
            "tight enough to reject single-ref network outliers."
        ),
    )
    return parser.parse_args(argv)


def resolve_profile_defaults(args: argparse.Namespace) -> None:
    if args.fixture is None:
        args.fixture = HEALTH_FIXTURE if args.profile == "health" else DIAGNOSTIC_FIXTURE
    if args.report is None:
        args.report = DEFAULT_REPORT if args.profile == "health" else DIAGNOSTIC_REPORT
    if args.json is None:
        args.json = DEFAULT_JSON if args.profile == "health" else DIAGNOSTIC_JSON
    command = "python benchmarks\\verify_reference_baseline.py"
    if args.profile != "health":
        command += f" --profile {args.profile}"
    if args.cache_state != "warm":
        command += f" --cache-state {args.cache_state}"
    if args.per_ref_timeout != 60.0:
        command += f" --per-ref-timeout {args.per_ref_timeout}"
    args.reproduce_command = command


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    resolve_profile_defaults(args)
    args.fixture = args.fixture.resolve()
    args.report = args.report.resolve()
    args.json = args.json.resolve()
    if args.cache_dir is not None:
        args.cache_dir = args.cache_dir.resolve()
    if not args.fixture.exists():
        print(f"Fixture not found: {args.fixture}", file=sys.stderr)
        return 2
    return run_benchmark(args)


if __name__ == "__main__":
    exit_code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    # The hybrid checker intentionally shuts fallback pools with wait=False so
    # slow cancelled network calls do not block verification latency. In a
    # standalone benchmark those non-daemon worker threads can keep Python alive
    # after the report is written, so terminate the process with the recorded
    # benchmark exit code.
    os._exit(exit_code)

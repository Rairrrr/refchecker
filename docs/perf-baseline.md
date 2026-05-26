# RefChecker verify_reference performance baseline

## Run metadata
- Generated: 2026-05-26T10:01:29+00:00
- Fixture: `E:\CodeStudy\AI-Illusion\refchecker-src\tests\data\benchmark_refs.bib`
- Fixture entries: 39
- Fixture sha256: `b7bfee55841432183c582b6f94d81482ce058abf9f51c0994ee787a803921119`
- Semantic Scholar key present: True
- Cache state: warm
- Cache directory: `C:\Users\Administrator\AppData\Local\Temp\refchecker-benchmark-cache`
- Fast-exit heuristic threshold: 3000.0 ms
- Infrastructure status: Network preflight failed: HTTPS_PROXY points at 127.0.0.1:9; configure a reachable proxy or unset HTTP(S)_PROXY before running the baseline.

## Summary stats
| Metric | Value |
|---|---:|
| Total references | 39 |
| Completed references | 0 |
| Total wall-clock | 0.00 s |
| p50 latency | 0.0 ms |
| p95 latency | 0.0 ms |
| p99 latency | 0.0 ms |
| Fast-exit heuristic hits | 0 |

## Status breakdown
| Status | Count |
|---|---:|

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|

## Histogram
```text
(no successful timings)
```

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py
```

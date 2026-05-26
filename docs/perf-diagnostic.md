# RefChecker verify_reference performance baseline

## Run metadata
- Profile: diagnostic
- Generated: 2026-05-26T15:34:52+00:00
- Fixture: `E:\CodeStudy\AI-Illusion\refchecker-src\tests\data\benchmark_refs.bib`
- Fixture entries: 39
- Fixture sha256: `0f8c45a4c8d902dd6e5bfbd7e9e0fee4c1c9175bd48a4df030ffcc4796cfdf8b`
- Semantic Scholar key present: True
- Cache state: warm
- Cache directory: `C:\Users\Administrator\AppData\Local\Temp\refchecker-benchmark-cache`
- Fast-exit heuristic threshold: 3000.0 ms
- Per-ref harness timeout: 30.0 s (excluded from p50/p95/p99 on timeout)
- Infrastructure status: one or more references skipped/failed due infrastructure or exception

## Summary stats
| Metric | Value |
|---|---:|
| Total references | 39 |
| Completed references | 38 |
| Total wall-clock | 100.73 s |
| p50 latency | 860.7 ms |
| p95 latency | 7,744.3 ms |
| p99 latency | 13,545.3 ms |
| Fast-exit heuristic hits | 32 |

## Status breakdown
| Status | Count |
|---|---:|
| harness_timeout | 1 |
| unverified | 6 |
| verified | 32 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| doi | 4 | 9,878.2 ms |
| semantic_scholar | 35 | 739.4 ms |

## Histogram
```text
1.3 ms - 1,358.6 ms | ################################ 28
1,358.6 ms - 2,715.8 ms | ###### 5
2,715.8 ms - 4,073.1 ms |  0
4,073.1 ms - 5,430.3 ms | # 1
5,430.3 ms - 6,787.6 ms | ## 2
6,787.6 ms - 8,144.8 ms |  0
8,144.8 ms - 9,502.1 ms |  0
9,502.1 ms - 10,859.3 ms |  0
10,859.3 ms - 12,216.6 ms |  0
12,216.6 ms - 13,573.8 ms | ## 2
```

## Orchestrator observability
| Counter | Value | Reading |
|---|---:|---|
| fanout_cancelled_count | 2 | Fan-out orchestration calls that early-returned before waiting on all submitted futures (I9 + non-arxiv winner short-circuit). |
| identity_rejected_count | 0 | Complete-data candidates rejected by the IdentityResolver - wrong-paper risk caught by the gate. |
| api_retry_sleep_seconds | 2.08 | Cumulative time spent in Phase 2 retry sleeps (I3 capped this from 1+3 retries to 1; counter is the proof of how much remained). |

## Per-API timing breakdown
Cumulative wall-clock spent inside each checker across all refs. Sum can exceed total wall-clock because the fan-out runs multiple checkers in parallel per ref — what matters is which API takes the longest individual share.

| API | Total time | % of run | Semaphore wait |
|---|---:|---:|---:|
| semantic_scholar | 40.17 s | 39.9% | 0.00 s |
| crossref | 4.75 s | 4.7% | 0.00 s |
| openalex | 3.84 s | 3.8% | 0.00 s |
| arxiv_citation | 2.74 s | 2.7% | 0.00 s |
| dblp | 0.19 s | 0.2% | 0.00 s |
| acl_anthology | 0.05 s | 0.0% | 0.00 s |

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 37 | `fake9999arxiv` | harness_timeout | semantic_scholar | 30,005.5 ms | false | harness_timeout: verify_reference exceeded --per-ref-timeout (30.0s); excluded from p50/p95/p99 |
| 39 | `fake2019self_organizing_transformers` | unverified | doi | 13,573.8 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview; url: Non-existent web page: https://doi.org/10.0000/fake.self.organizing.transformers |
| 36 | `fake2019sparse_retraining` | unverified | doi | 13,496.8 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview; url: Non-existent web page: https://doi.org/10.0000/fake.pruning.2019 |
| 4 | `goodfellow2014gan` | unverified | semantic_scholar | 6,729.2 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic; checker failures: OpenReview: 'NoneType' object has no attribute 'strip' |
| 38 | `fake2017goodfellow_rl` | unverified | doi | 6,259.6 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview; url: Non-existent web page: https://doi.org/10.0000/fake.goodfellow.rl |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py --profile diagnostic --per-ref-timeout 30.0
```

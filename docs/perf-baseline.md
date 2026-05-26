# RefChecker verify_reference performance baseline

## Run metadata
- Profile: health
- Generated: 2026-05-26T15:33:07+00:00
- Fixture: `E:\CodeStudy\AI-Illusion\refchecker-src\tests\data\benchmark_health_refs.bib`
- Fixture entries: 22
- Fixture sha256: `b9d70ae73c42cf2932ccec689e2ac2610123458be0cacf5b040daf0f061accef`
- Semantic Scholar key present: True
- Cache state: warm
- Cache directory: `C:\Users\Administrator\AppData\Local\Temp\refchecker-benchmark-cache`
- Fast-exit heuristic threshold: 3000.0 ms
- Per-ref harness timeout: 30.0 s (excluded from p50/p95/p99 on timeout)

## Summary stats
| Metric | Value |
|---|---:|
| Total references | 22 |
| Completed references | 22 |
| Total wall-clock | 22.46 s |
| p50 latency | 880.7 ms |
| p95 latency | 3,438.3 ms |
| p99 latency | 4,527.3 ms |
| Fast-exit heuristic hits | 20 |

## Status breakdown
| Status | Count |
|---|---:|
| unverified | 2 |
| verified | 20 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| semantic_scholar | 22 | 880.7 ms |

## Histogram
```text
14.1 ms - 492.6 ms | ################################ 9
492.6 ms - 971.2 ms | ##################### 6
971.2 ms - 1,449.7 ms | ####### 2
1,449.7 ms - 1,928.2 ms |  0
1,928.2 ms - 2,406.7 ms | ########### 3
2,406.7 ms - 2,885.2 ms |  0
2,885.2 ms - 3,363.8 ms |  0
3,363.8 ms - 3,842.3 ms | #### 1
3,842.3 ms - 4,320.8 ms |  0
4,320.8 ms - 4,799.3 ms | #### 1
```

## Orchestrator observability
| Counter | Value | Reading |
|---|---:|---|
| fanout_cancelled_count | 1 | Fan-out orchestration calls that early-returned before waiting on all submitted futures (I9 + non-arxiv winner short-circuit). |
| identity_rejected_count | 0 | Complete-data candidates rejected by the IdentityResolver - wrong-paper risk caught by the gate. |
| api_retry_sleep_seconds | 0.00 | Cumulative time spent in Phase 2 retry sleeps (I3 capped this from 1+3 retries to 1; counter is the proof of how much remained). |

## Per-API timing breakdown
Cumulative wall-clock spent inside each checker across all refs. Sum can exceed total wall-clock because the fan-out runs multiple checkers in parallel per ref — what matters is which API takes the longest individual share.

| API | Total time | % of run | Semaphore wait |
|---|---:|---:|---:|
| semantic_scholar | 5.18 s | 23.1% | 0.00 s |
| arxiv_citation | 0.81 s | 3.6% | 0.00 s |
| openalex | 0.06 s | 0.2% | 0.00 s |
| crossref | 0.03 s | 0.2% | 0.00 s |
| dblp | 0.02 s | 0.1% | 0.00 s |
| acl_anthology | 0.00 s | 0.0% | 0.00 s |

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 22 | `fake2017goodfellow_rl` | unverified | semantic_scholar | 4,799.3 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 21 | `fake2025quantum_citations` | unverified | semantic_scholar | 3,503.9 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic |
| 1 | `devlin2018bert` | verified | semantic_scholar | 2,191.1 ms | true | - |
| 16 | `kipf2017gcn` | verified | semantic_scholar | 2,135.1 ms | true | url: Reference could include arXiv URL: https://arxiv.org/abs/1609.02907 |
| 18 | `peters2018elmo` | verified | semantic_scholar | 2,066.9 ms | true | url: Reference could include arXiv URL: https://arxiv.org/abs/1802.05365 |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py --per-ref-timeout 30.0
```

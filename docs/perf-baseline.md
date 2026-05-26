# RefChecker verify_reference performance baseline

## Run metadata
- Profile: health
- Generated: 2026-05-26T12:30:28+00:00
- Fixture: `E:\CodeStudy\AI-Illusion\refchecker-src\tests\data\benchmark_health_refs.bib`
- Fixture entries: 22
- Fixture sha256: `b9d70ae73c42cf2932ccec689e2ac2610123458be0cacf5b040daf0f061accef`
- Semantic Scholar key present: True
- Cache state: warm
- Cache directory: `C:\Users\Administrator\AppData\Local\Temp\refchecker-benchmark-cache`
- Fast-exit heuristic threshold: 3000.0 ms

## Summary stats
| Metric | Value |
|---|---:|
| Total references | 22 |
| Completed references | 22 |
| Total wall-clock | 62.73 s |
| p50 latency | 656.7 ms |
| p95 latency | 9,410.3 ms |
| p99 latency | 23,078.7 ms |
| Fast-exit heuristic hits | 18 |

## Status breakdown
| Status | Count |
|---|---:|
| unverified | 2 |
| verified | 20 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 1 | 659.2 ms |
| semantic_scholar | 21 | 654.3 ms |

## Histogram
```text
1.4 ms - 2,670.5 ms | ################################ 18
2,670.5 ms - 5,339.6 ms |  0
5,339.6 ms - 8,008.7 ms |  0
8,008.7 ms - 10,677.9 ms | ##### 3
10,677.9 ms - 13,347.0 ms |  0
13,347.0 ms - 16,016.1 ms |  0
16,016.1 ms - 18,685.2 ms |  0
18,685.2 ms - 21,354.3 ms |  0
21,354.3 ms - 24,023.5 ms |  0
24,023.5 ms - 26,692.6 ms | ## 1
```

## Orchestrator observability
| Counter | Value | Reading |
|---|---:|---|
| fanout_cancelled_count | 0 | Futures successfully cancelled after a fan-out winner - effective early-exit savings. |
| identity_rejected_count | 0 | Complete-data candidates rejected by the IdentityResolver - wrong-paper risk caught by the gate. |

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 22 | `fake2017goodfellow_rl` | unverified | semantic_scholar | 26,692.6 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 21 | `fake2025quantum_citations` | unverified | semantic_scholar | 9,483.5 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic |
| 2 | `he2016resnet` | verified | semantic_scholar | 8,019.5 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1512.03385 |
| 3 | `radford2021clip` | verified | semantic_scholar | 8,011.8 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/2103.00020 |
| 16 | `kipf2017gcn` | verified | semantic_scholar | 1,972.8 ms | true | url: Reference could include arXiv URL: https://arxiv.org/abs/1609.02907 |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py
```

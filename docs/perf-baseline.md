# RefChecker verify_reference performance baseline

## Run metadata
- Profile: health
- Generated: 2026-05-26T11:36:59+00:00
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
| Total wall-clock | 116.41 s |
| p50 latency | 1,382.1 ms |
| p95 latency | 40,828.3 ms |
| p99 latency | 44,954.7 ms |
| Fast-exit heuristic hits | 16 |

## Status breakdown
| Status | Count |
|---|---:|
| unverified | 2 |
| verified | 20 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 1 | 2,201.7 ms |
| semantic_scholar | 21 | 1,356.3 ms |

## Histogram
```text
1.3 ms - 4,555.9 ms | ################################ 18
4,555.9 ms - 9,110.4 ms | #### 2
9,110.4 ms - 13,665.0 ms |  0
13,665.0 ms - 18,219.5 ms |  0
18,219.5 ms - 22,774.1 ms |  0
22,774.1 ms - 27,328.6 ms |  0
27,328.6 ms - 31,883.2 ms |  0
31,883.2 ms - 36,437.8 ms |  0
36,437.8 ms - 40,992.3 ms |  0
40,992.3 ms - 45,546.9 ms | #### 2
```

## Orchestrator observability
| Counter | Value | Reading |
|---|---:|---|
| fanout_cancelled_count | 0 | Futures successfully cancelled after a fan-out winner - effective early-exit savings. |
| identity_rejected_count | 0 | Complete-data candidates rejected by the IdentityResolver - wrong-paper risk caught by the gate. |

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 16 | `kipf2017gcn` | verified | semantic_scholar | 45,546.9 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1609.02907 |
| 17 | `hamilton2017graphsage` | verified | semantic_scholar | 42,727.0 ms | false | author: Author 2 mismatch: cited: Rex Ying source says: Z. Ying; url: Reference could include arXiv URL: https://arxiv.org/abs/1706.02216 |
| 22 | `fake2017goodfellow_rl` | unverified | semantic_scholar | 4,754.1 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 4 | `brown2020language` | verified | semantic_scholar | 4,692.1 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/2005.14165 |
| 14 | `sutskever2014sequence` | verified | semantic_scholar | 3,689.1 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1409.3215 |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py
```

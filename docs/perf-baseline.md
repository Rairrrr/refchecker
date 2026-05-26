# RefChecker verify_reference performance baseline

## Run metadata
- Profile: health
- Generated: 2026-05-26T11:56:29+00:00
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
| Total wall-clock | 163.97 s |
| p50 latency | 885.6 ms |
| p95 latency | 23,383.8 ms |
| p99 latency | 56,424.8 ms |
| Fast-exit heuristic hits | 16 |

## Status breakdown
| Status | Count |
|---|---:|
| unverified | 2 |
| verified | 20 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 1 | 643.1 ms |
| semantic_scholar | 21 | 889.9 ms |

## Histogram
```text
1.6 ms - 6,519.1 ms | ################################ 17
6,519.1 ms - 13,036.5 ms |  0
13,036.5 ms - 19,554.0 ms |  0
19,554.0 ms - 26,071.5 ms | ######## 4
26,071.5 ms - 32,588.9 ms |  0
32,588.9 ms - 39,106.4 ms |  0
39,106.4 ms - 45,623.8 ms |  0
45,623.8 ms - 52,141.3 ms |  0
52,141.3 ms - 58,658.7 ms |  0
58,658.7 ms - 65,176.2 ms | ## 1
```

## Orchestrator observability
| Counter | Value | Reading |
|---|---:|---|
| fanout_cancelled_count | 0 | Futures successfully cancelled after a fan-out winner - effective early-exit savings. |
| identity_rejected_count | 0 | Complete-data candidates rejected by the IdentityResolver - wrong-paper risk caught by the gate. |

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 17 | `hamilton2017graphsage` | verified | semantic_scholar | 65,176.2 ms | false | author: Author 2 mismatch: cited: Rex Ying source says: Z. Ying; url: Reference could include arXiv URL: https://arxiv.org/abs/1706.02216 |
| 21 | `fake2025quantum_citations` | unverified | semantic_scholar | 23,503.1 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic |
| 19 | `devlin2019bert_yearoff` | verified | semantic_scholar | 21,116.8 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1810.04805 |
| 18 | `peters2018elmo` | verified | semantic_scholar | 21,053.1 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1802.05365 |
| 3 | `radford2021clip` | verified | semantic_scholar | 21,027.6 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/2103.00020 |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py
```

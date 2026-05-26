# RefChecker verify_reference performance baseline

## Run metadata
- Profile: health
- Generated: 2026-05-26T11:19:37+00:00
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
| Total wall-clock | 121.99 s |
| p50 latency | 1,294.9 ms |
| p95 latency | 22,967.5 ms |
| p99 latency | 38,619.0 ms |
| Fast-exit heuristic hits | 13 |

## Status breakdown
| Status | Count |
|---|---:|
| unverified | 2 |
| verified | 20 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 1 | 3,659.4 ms |
| semantic_scholar | 21 | 1,289.4 ms |

## Histogram
```text
12.1 ms - 4,287.0 ms | ################################ 17
4,287.0 ms - 8,561.9 ms | #### 2
8,561.9 ms - 12,836.9 ms |  0
12,836.9 ms - 17,111.8 ms |  0
17,111.8 ms - 21,386.8 ms |  0
21,386.8 ms - 25,661.7 ms | #### 2
25,661.7 ms - 29,936.7 ms |  0
29,936.7 ms - 34,211.6 ms |  0
34,211.6 ms - 38,486.6 ms |  0
38,486.6 ms - 42,761.5 ms | ## 1
```

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 18 | `peters2018elmo` | verified | semantic_scholar | 42,761.5 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1802.05365 |
| 16 | `kipf2017gcn` | verified | semantic_scholar | 23,035.3 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1609.02907 |
| 3 | `radford2021clip` | verified | semantic_scholar | 21,679.6 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/2103.00020 |
| 22 | `fake2017goodfellow_rl` | unverified | semantic_scholar | 8,266.8 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 14 | `sutskever2014sequence` | verified | semantic_scholar | 7,682.3 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1409.3215 |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py
```

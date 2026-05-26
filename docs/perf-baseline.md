# RefChecker verify_reference performance baseline

## Run metadata
- Generated: 2026-05-26T10:52:35+00:00
- Fixture: `E:\CodeStudy\AI-Illusion\refchecker-src\tests\data\benchmark_refs.bib`
- Fixture entries: 39
- Fixture sha256: `b7bfee55841432183c582b6f94d81482ce058abf9f51c0994ee787a803921119`
- Semantic Scholar key present: True
- Cache state: warm
- Cache directory: `C:\Users\Administrator\AppData\Local\Temp\refchecker-benchmark-cache`
- Fast-exit heuristic threshold: 3000.0 ms
- Infrastructure status: one or more references skipped/failed due infrastructure or exception

## Summary stats
| Metric | Value |
|---|---:|
| Total references | 39 |
| Completed references | 38 |
| Total wall-clock | 686.76 s |
| p50 latency | 5,368.6 ms |
| p95 latency | 43,194.6 ms |
| p99 latency | 46,724.0 ms |
| Fast-exit heuristic hits | 13 |

## Status breakdown
| Status | Count |
|---|---:|
| skipped | 1 |
| unverified | 6 |
| verified | 32 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 2 | 77,124.6 ms |
| semantic_scholar | 37 | 5,475.8 ms |

## Histogram
```text
1.3 ms - 4,839.0 ms | ################################ 16
4,839.0 ms - 9,676.7 ms | ########## 5
9,676.7 ms - 14,514.4 ms | ## 1
14,514.4 ms - 19,352.0 ms | ## 1
19,352.0 ms - 24,189.7 ms | ################ 8
24,189.7 ms - 29,027.4 ms | ## 1
29,027.4 ms - 33,865.1 ms | ## 1
33,865.1 ms - 38,702.8 ms | ## 1
38,702.8 ms - 43,540.4 ms | #### 2
43,540.4 ms - 48,378.1 ms | #### 2
```

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 37 | `fake9999arxiv` | skipped | arxiv_citation | 152,056.5 ms | false | unverified: All available checkers failed: ArXiv: Could not fetch ArXiv BibTeX for 9999.99999; Semantic Scholar API failed: arxiv_api_network_error; url: Non-existent web page: https://arxiv.org/abs/9999.99999 |
| 20 | `bahdanau2014neural` | verified | semantic_scholar | 48,378.1 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1409.0473 |
| 8 | `raffel2020t5` | verified | semantic_scholar | 43,907.6 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1910.10683 |
| 31 | `oord2018cpc` | verified | semantic_scholar | 43,068.7 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1807.03748 |
| 33 | `ronneberger2015unet` | verified | semantic_scholar | 42,996.1 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1505.04597 |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py
```

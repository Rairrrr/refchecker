# RefChecker verify_reference performance baseline

## Run metadata
- Generated: 2026-05-26T10:52:10+00:00
- Fixture: `E:\CodeStudy\AI-Illusion\refchecker-src\tests\data\benchmark_refs.bib`
- Fixture entries: 3
- Fixture sha256: `b7bfee55841432183c582b6f94d81482ce058abf9f51c0994ee787a803921119`
- Semantic Scholar key present: True
- Cache state: warm
- Cache directory: `C:\Users\Administrator\AppData\Local\Temp\refchecker-benchmark-cache`
- Fast-exit heuristic threshold: 3000.0 ms

## Summary stats
| Metric | Value |
|---|---:|
| Total references | 3 |
| Completed references | 3 |
| Total wall-clock | 5.66 s |
| p50 latency | 2,000.7 ms |
| p95 latency | 2,783.5 ms |
| p99 latency | 2,853.0 ms |
| Fast-exit heuristic hits | 3 |

## Status breakdown
| Status | Count |
|---|---:|
| verified | 3 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 2 | 1,392.5 ms |
| semantic_scholar | 1 | 2,870.4 ms |

## Histogram
```text
784.3 ms - 992.9 ms | ################################ 1
992.9 ms - 1,201.5 ms |  0
1,201.5 ms - 1,410.2 ms |  0
1,410.2 ms - 1,618.8 ms |  0
1,618.8 ms - 1,827.4 ms |  0
1,827.4 ms - 2,036.0 ms | ################################ 1
2,036.0 ms - 2,244.6 ms |  0
2,244.6 ms - 2,453.2 ms |  0
2,453.2 ms - 2,661.8 ms |  0
2,661.8 ms - 2,870.4 ms | ################################ 1
```

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 3 | `he2016resnet` | verified | semantic_scholar | 2,870.4 ms | true | url: Reference could include arXiv URL: https://arxiv.org/abs/1512.03385 |
| 2 | `devlin2018bert` | verified | arxiv_citation | 2,000.7 ms | true | - |
| 1 | `vaswani2017attention` | verified | arxiv_citation | 784.3 ms | true | - |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py
```

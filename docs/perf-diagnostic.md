# RefChecker verify_reference performance baseline

## Run metadata
- Profile: diagnostic
- Generated: 2026-05-26T11:22:27+00:00
- Fixture: `E:\CodeStudy\AI-Illusion\refchecker-src\tests\data\benchmark_refs.bib`
- Fixture entries: 39
- Fixture sha256: `b7bfee55841432183c582b6f94d81482ce058abf9f51c0994ee787a803921119`
- Semantic Scholar key present: True
- Cache state: warm
- Cache directory: `C:\Users\Administrator\AppData\Local\Temp\refchecker-benchmark-cache`
- Fast-exit heuristic threshold: 3000.0 ms

## Summary stats
| Metric | Value |
|---|---:|
| Total references | 39 |
| Completed references | 39 |
| Total wall-clock | 406.88 s |
| p50 latency | 2,864.2 ms |
| p95 latency | 43,047.7 ms |
| p99 latency | 62,472.0 ms |
| Fast-exit heuristic hits | 19 |

## Status breakdown
| Status | Count |
|---|---:|
| unverified | 7 |
| verified | 32 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 3 | 2,096.7 ms |
| semantic_scholar | 36 | 2,884.4 ms |

## Histogram
```text
1.3 ms - 7,315.4 ms | ################################ 29
7,315.4 ms - 14,629.5 ms |  0
14,629.5 ms - 21,943.6 ms | # 1
21,943.6 ms - 29,257.7 ms | #### 4
29,257.7 ms - 36,571.9 ms | # 1
36,571.9 ms - 43,886.0 ms | ## 2
43,886.0 ms - 51,200.1 ms | # 1
51,200.1 ms - 58,514.2 ms |  0
58,514.2 ms - 65,828.3 ms |  0
65,828.3 ms - 73,142.4 ms | # 1
```

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 4 | `goodfellow2014gan` | unverified | semantic_scholar | 73,142.4 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic; checker failures: OpenReview: 'NoneType' object has no attribute 'strip' |
| 8 | `raffel2020t5` | verified | semantic_scholar | 45,062.4 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1910.10683 |
| 5 | `kingma2014adam` | verified | semantic_scholar | 42,823.8 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1412.6980 |
| 9 | `dosovitskiy2021vit` | verified | semantic_scholar | 42,129.4 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/2010.11929 |
| 37 | `fake9999arxiv` | unverified | arxiv_citation | 30,324.6 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar; checker failures: ArXiv: Could not fetch ArXiv BibTeX for 9999.99999; url: Non-existent web page: https://arxiv.org/abs/9999.99999 |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py --profile diagnostic
```

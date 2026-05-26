# RefChecker verify_reference performance baseline

## Run metadata
- Generated: 2026-05-26T07:46:41+00:00
- Fixture: `E:\CodeStudy\AI-Illusion\refchecker-src\tests\data\benchmark_refs.bib`
- Fixture entries: 39
- Fixture sha256: `b01230e159ae9d206eb047d6f4a04a74ff6fe54100135a1f81717573e41db469`
- Semantic Scholar key present: True
- Cache state: warm
- Cache directory: `C:\Users\Administrator\AppData\Local\Temp\refchecker-benchmark-cache`
- Fast-exit heuristic threshold: 3000.0 ms

## Summary stats
| Metric | Value |
|---|---:|
| Total references | 39 |
| Completed references | 39 |
| Total wall-clock | 119.62 s |
| p50 latency | 1,791.7 ms |
| p95 latency | 8,876.7 ms |
| p99 latency | 9,490.0 ms |
| Fast-exit heuristic hits | 24 |

## Status breakdown
| Status | Count |
|---|---:|
| unverified | 5 |
| verified | 34 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 25 | 1,791.7 ms |
| semantic_scholar | 14 | 2,533.6 ms |

## Histogram
```text
194.5 ms - 1,128.1 ms | ##################### 9
1,128.1 ms - 2,061.8 ms | ################################ 14
2,061.8 ms - 2,995.4 ms | ## 1
2,995.4 ms - 3,929.0 ms | ####### 3
3,929.0 ms - 4,862.6 ms | ####### 3
4,862.6 ms - 5,796.2 ms | ####### 3
5,796.2 ms - 6,729.8 ms | ## 1
6,729.8 ms - 7,663.4 ms |  0
7,663.4 ms - 8,597.0 ms | ##### 2
8,597.0 ms - 9,530.6 ms | ####### 3
```

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 4 | `goodfellow2014gan` | verified | arxiv_citation | 9,530.6 ms | false | title: Title mismatch: cited: Generative Adversarial Nets source says: Generative Adversarial Networks; title: Inaccurate title: cited as 'Generative Adversarial Nets' but ArXiv paper is titled 'Generative Adversarial Networks' |
| 36 | `fake2019sparse_retraining` | unverified | semantic_scholar | 9,423.7 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 39 | `fake2019self_organizing_transformers` | unverified | semantic_scholar | 8,815.9 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 38 | `fake2017goodfellow_rl` | unverified | semantic_scholar | 8,134.8 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 37 | `fake9999arxiv` | unverified | arxiv_citation | 7,876.3 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar; checker failures: ArXiv: Could not fetch ArXiv BibTeX for 9999.99999; url: Non-existent web page: https://arxiv.org/abs/9999.99999 |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py
```

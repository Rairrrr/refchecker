# RefChecker verify_reference performance baseline

## Run metadata
- Profile: diagnostic
- Generated: 2026-05-26T11:59:26+00:00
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
| Total wall-clock | 183.10 s |
| p50 latency | 921.1 ms |
| p95 latency | 22,199.2 ms |
| p99 latency | 27,803.3 ms |
| Fast-exit heuristic hits | 28 |

## Status breakdown
| Status | Count |
|---|---:|
| unverified | 7 |
| verified | 32 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 3 | 654.9 ms |
| semantic_scholar | 36 | 925.9 ms |

## Histogram
```text
1.4 ms - 3,054.5 ms | ################################ 29
3,054.5 ms - 6,107.6 ms | #### 4
6,107.6 ms - 9,160.6 ms |  0
9,160.6 ms - 12,213.7 ms |  0
12,213.7 ms - 15,266.8 ms |  0
15,266.8 ms - 18,319.8 ms |  0
18,319.8 ms - 21,372.9 ms | ## 2
21,372.9 ms - 24,426.0 ms | ### 3
24,426.0 ms - 27,479.0 ms |  0
27,479.0 ms - 30,532.1 ms | # 1
```

## Orchestrator observability
| Counter | Value | Reading |
|---|---:|---|
| fanout_cancelled_count | 0 | Futures successfully cancelled after a fan-out winner - effective early-exit savings. |
| identity_rejected_count | 0 | Complete-data candidates rejected by the IdentityResolver - wrong-paper risk caught by the gate. |

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 37 | `fake9999arxiv` | unverified | arxiv_citation | 30,532.1 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar; checker failures: ArXiv: Could not fetch ArXiv BibTeX for 9999.99999; url: Non-existent web page: https://arxiv.org/abs/9999.99999 |
| 38 | `fake2017goodfellow_rl` | unverified | semantic_scholar | 23,351.1 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 4 | `goodfellow2014gan` | unverified | semantic_scholar | 22,071.2 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic; checker failures: OpenReview: 'NoneType' object has no attribute 'strip' |
| 23 | `hamilton2017graphsage` | verified | semantic_scholar | 22,044.8 ms | false | author: Author 2 mismatch: cited: Rex Ying source says: Z. Ying; url: Reference could include arXiv URL: https://arxiv.org/abs/1706.02216 |
| 21 | `graves2013speech` | verified | semantic_scholar | 21,044.2 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1303.5778 |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py --profile diagnostic
```

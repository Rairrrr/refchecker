# RefChecker verify_reference performance baseline

## Run metadata
- Profile: diagnostic
- Generated: 2026-05-26T11:39:05+00:00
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
| Total wall-clock | 194.53 s |
| p50 latency | 2,615.3 ms |
| p95 latency | 33,998.7 ms |
| p99 latency | 42,113.2 ms |
| Fast-exit heuristic hits | 22 |

## Status breakdown
| Status | Count |
|---|---:|
| unverified | 7 |
| verified | 32 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 3 | 2,135.8 ms |
| semantic_scholar | 36 | 2,626.2 ms |

## Histogram
```text
1.4 ms - 4,214.3 ms | ################################ 33
4,214.3 ms - 8,427.2 ms | ### 3
8,427.2 ms - 12,640.1 ms |  0
12,640.1 ms - 16,853.0 ms |  0
16,853.0 ms - 21,065.9 ms |  0
21,065.9 ms - 25,278.8 ms |  0
25,278.8 ms - 29,491.7 ms |  0
29,491.7 ms - 33,704.6 ms | # 1
33,704.6 ms - 37,917.5 ms |  0
37,917.5 ms - 42,130.4 ms | ## 2
```

## Orchestrator observability
| Counter | Value | Reading |
|---|---:|---|
| fanout_cancelled_count | 0 | Futures successfully cancelled after a fan-out winner - effective early-exit savings. |
| identity_rejected_count | 0 | Complete-data candidates rejected by the IdentityResolver - wrong-paper risk caught by the gate. |

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 34 | `shazeer2017moe` | verified | semantic_scholar | 42,130.4 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1701.06538 |
| 33 | `ronneberger2015unet` | verified | semantic_scholar | 42,085.3 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1505.04597 |
| 39 | `fake2019self_organizing_transformers` | unverified | semantic_scholar | 33,100.2 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 5 | `kingma2014adam` | verified | semantic_scholar | 7,952.4 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1412.6980 |
| 20 | `bahdanau2014neural` | verified | semantic_scholar | 6,264.0 ms | false | url: Reference could include arXiv URL: https://arxiv.org/abs/1409.0473 |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py --profile diagnostic
```

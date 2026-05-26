# RefChecker verify_reference performance baseline

## Run metadata
- Profile: diagnostic
- Generated: 2026-05-26T12:31:55+00:00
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
| Total wall-clock | 182.27 s |
| p50 latency | 1,449.7 ms |
| p95 latency | 10,607.3 ms |
| p99 latency | 20,602.3 ms |
| Fast-exit heuristic hits | 21 |

## Status breakdown
| Status | Count |
|---|---:|
| skipped | 1 |
| unverified | 6 |
| verified | 32 |

## Per-source breakdown
| Source | Count | Median latency |
|---|---:|---:|
| arxiv_citation | 3 | 948.2 ms |
| semantic_scholar | 36 | 1,540.7 ms |

## Histogram
```text
1.4 ms - 2,554.0 ms | ################################ 22
2,554.0 ms - 5,106.7 ms | ####### 5
5,106.7 ms - 7,659.4 ms | # 1
7,659.4 ms - 10,212.0 ms | ######### 6
10,212.0 ms - 12,764.7 ms | #### 3
12,764.7 ms - 15,317.3 ms |  0
15,317.3 ms - 17,870.0 ms |  0
17,870.0 ms - 20,422.7 ms |  0
20,422.7 ms - 22,975.3 ms |  0
22,975.3 ms - 25,528.0 ms | # 1
```

## Orchestrator observability
| Counter | Value | Reading |
|---|---:|---|
| fanout_cancelled_count | 0 | Futures successfully cancelled after a fan-out winner - effective early-exit savings. |
| identity_rejected_count | 0 | Complete-data candidates rejected by the IdentityResolver - wrong-paper risk caught by the gate. |

## Top 5 slowest individual refs
| # | Key | Status | Source | Latency | Fast exit | Error summary |
|---:|---|---|---|---:|---|---|
| 37 | `fake9999arxiv` | skipped | arxiv_citation | 31,457.4 ms | false | unverified: All available checkers failed: ArXiv: Could not fetch ArXiv BibTeX for 9999.99999; Semantic Scholar API failed: arxiv_api_network_error; url: Non-existent web page: https://arxiv.org/abs/9999.99999 |
| 4 | `goodfellow2014gan` | unverified | semantic_scholar | 25,528.0 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic; checker failures: OpenReview: 'NoneType' object has no attribute 'strip' |
| 36 | `fake2019sparse_retraining` | unverified | semantic_scholar | 12,215.2 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 39 | `fake2019self_organizing_transformers` | unverified | semantic_scholar | 10,323.6 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |
| 38 | `fake2017goodfellow_rl` | unverified | semantic_scholar | 10,282.5 ms | false | unverified: Paper not found by any checker; no match in Semantic Scholar, CrossRef, OpenAlex, DBLP, ACL Anthology, Chinese Academic, OpenReview |

## Reproducing
```powershell
cd E:\CodeStudy\AI-Illusion\refchecker-src
python benchmarks\verify_reference_baseline.py --profile diagnostic
```

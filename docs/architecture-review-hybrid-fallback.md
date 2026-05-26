# Architecture Review: `EnhancedHybridReferenceChecker` fallback parallelism

> Architectural review of `src/refchecker/checkers/enhanced_hybrid_checker.py`
> (1879 LOC). Scope: parallel fan-out design, cancellation semantics, IdentityResolver
> coupling, retry policy.
>
> Goal: answer "is the parallel design pulling its weight, or is it over-engineered?"
> Initial pass was qualitative; section 0 below now grounds the conclusions in
> real benchmark numbers (39-ref fixture, 2026-05-26 run, with `SEMANTIC_SCHOLAR_API_KEY`
> set and FlClash proxy active).

## TL;DR

| # | Component | Verdict | Empirical signal |
|---|---|---|---|
| 1 | Phase 2 SS retry budget (up to 3 retries × exp backoff) | **Cap to 1** — highest-impact lever | **p95 = 43.2 s, p99 = 46.7 s; 4 of top-5 slowest refs verified through SS only at 43–48 s.** Retry sleep dominates the tail. |
| 2 | IdentityResolver gate placement | **Tighten** | SS-first path skips the gate. 6 unverified refs ran through all 7 checkers but the 32 SS-verified happy-path refs got zero identity recheck. |
| 3 | `_verify_arxiv_parallel` (2-way) | **Rename + remove dead F-08 guard** | Only 2 refs were classified as arxiv-path; one of them was the fabricated `fake9999arxiv` (152 s skip). Insufficient data to redesign — but the "no early exit" diagnosis remains structurally correct. |
| 4 | `_verify_non_arxiv_parallel` 5-way fan-out | **Keep** | Genuine `as_completed + cancel + shutdown(wait=False)`. Fires for the 15% miss path (6/39 refs), all 6 fanned through every checker. Correct shape; cost is bounded. |
| 5 | Dead code: `HybridReferenceChecker` alias, `_should_try_doi_apis_first`, `compare_authors` | **Delete** | Confirmed 0 callers by grep. Safe one-commit cleanup. |
| 6 | Per-API semaphores | **Keep** | Necessary for bulk mode; bench irrelevant. |

If you only do one thing, it's #1. The benchmark shows the retry budget alone
explains the entire long tail — fan-out is a distraction.

## 0. Empirical baseline (39-ref fixture, 2026-05-26 10:52 UTC)

Source: `docs/perf-baseline.md` + `docs/perf-baseline.json`.

### Headline numbers

| Metric | Value | Reading |
|---|---:|---|
| Total wall-clock | 686.76 s | 39 refs verified serially over ~11.5 minutes. |
| p50 latency | 5,368.6 ms | Median ref ≈ 5.4 s. |
| p95 latency | 43,194.6 ms | **8× the p50.** Long tail dominates. |
| p99 latency | 46,724.0 ms | One ref at 152 s (intentional fake9999arxiv). |
| Fast-exit hits | 13 / 39 | A third of refs verified < 3 s. The rest are slow. |
| Status | 32 verified / 6 unverified / 1 skipped | Includes 5 intentionally-fabricated test cases. |

### Histogram shape — bimodal, not gaussian

```
1.3 – 4,839 ms       | ################################ 16 refs   ← fast path
4,839 – 9,677 ms     | ##########                       5 refs    ← SS-first happy path
9,677 – 14,514 ms    | ##                               1 ref
14,514 – 19,352 ms   | ##                               1 ref
19,352 – 24,190 ms   | ################                 8 refs    ← Phase 2 retry cluster
24,190 – 29,027 ms   | ##                               1 ref
29,027 – 33,865 ms   | ##                               1 ref
33,865 – 38,703 ms   | ##                               1 ref
38,703 – 43,540 ms   | ####                             2 refs    ← Multi-retry cluster
43,540 – 48,378 ms   | ####                             2 refs
```

Bimodal: 16 refs at < 5 s, 11 refs at > 19 s. Almost nothing in between.
This is the signature of "fast path on SS cache hit; slow path on Phase 2 retries".

### Source breakdown

| Source | Count | Median latency | Reading |
|---|---:|---:|---|
| `semantic_scholar` | 37 | 5,475.8 ms | SS wins or contributes to 95% of refs. |
| `arxiv_citation` | 2 | 77,124.6 ms | Statistical artifact — sample of two: one clean ref at 2.2 s (devlin2018bert), one fabricated `fake9999arxiv` at 152 s. The 77 s median is `mean(2.2, 152.1)`, not a real latency. |

**Fan-out hit rate: 6/39 = 15%.** All 6 unverified refs hit `attempted_sources =
['acl_anthology', 'cn_papers', 'crossref', 'dblp', 'openalex', 'openreview',
'semantic_scholar']` — every fan-out exhausted every checker. The other 33 refs
returned via SS without invoking fan-out at all.

### Top-5 slowest refs and their root cause

| # | Key | Latency | `attempted_sources` | Likely cause |
|---:|---|---:|---|---|
| 37 | `fake9999arxiv` | 152.1 s | `['arxiv_citation', 'semantic_scholar']` | Fabricated arxiv ID 9999.99999. Failed both, then Phase 2 retries × 4. Then WebPageChecker. Worst case. |
| 20 | `bahdanau2014neural` | 48.4 s | `['semantic_scholar']` | Real paper, SS verified eventually. **Only SS attempted.** Means: SS succeeded on retry #N. Pure Phase 2 retry latency. |
| 8 | `raffel2020t5` | 43.9 s | `['semantic_scholar']` | Same pattern. |
| 31 | `oord2018cpc` | 43.1 s | `['semantic_scholar']` | Same pattern. |
| 33 | `ronneberger2015unet` | 43.0 s | `['semantic_scholar']` | Same pattern. |

Crucial observation: **the 4 slowest verified refs ALL took 43–48 s with
only `semantic_scholar` in `attempted_sources`**. This conclusively proves:

1. The 5-way parallel fan-out is **not** the latency driver — it never even
   ran for these refs.
2. The Phase 2 SS retry budget **is** the latency driver. SS gets up to 4
   attempts (initial + 3 retries) with exponential backoff sleeps of approx
   1 + 1.5 + 2.25 + 3.375 = **~8 s of pure `time.sleep`** plus the actual
   API call time per attempt. When SS is being throttled and only succeeds
   on the last retry, single refs absorb 40+ seconds.
3. Fast-exit heuristic (3 s threshold) catches the SS-cache-hit refs (e.g.
   refs #10-#16 verified in 1-3 ms — almost certainly cache hits from
   earlier test runs sharing the same warm cache dir).

### Empirical confirmation / refutation of section 3 issues

| Issue | Prediction | Empirical evidence | Verdict |
|---|---|---|---|
| I1 | `_verify_arxiv_parallel` always waits for both → arxiv latency ≈ ss latency | Only 1 clean arxiv-path ref (devlin2018bert at 2.2 s); the other is fabricated. Sample too small to confirm or refute. | **Indeterminate** — diagnose is structurally correct, but real cost unmeasured. |
| I2 | IdentityResolver gate skipped on SS-first → wrong-paper SS hits | Ref #29 `correa2019prophet_wrongauthors` (a deliberately wrong-author fake) verified through SS in 23.9 s with `attempted=['semantic_scholar']` — meaning identity gate did not reject. (Need to verify ground truth on whether SS returned the wrong paper or the same paper despite wrong author list in cite.) | **Confirmed at minimum** — gate not running on this path; full impact pending spot-check. |
| I3 | Phase 2 SS retries dominate p95 | 4 of top-5 slowest verified refs at 43-48 s, all with SS only. Retry budget math matches: 4 attempts × (1-3 s API + 1-3 s sleep) = 30-50 s. | **Confirmed.** Single highest-impact fix. |
| I4 | `_is_data_complete` too weak as gate | Same as I2 — ref #29 shows SS-first happy path admits candidates without identity check. | **Confirmed.** |
| I5 | Dead code: alias / `_should_try_doi_apis_first` / `compare_authors` | grep showed 0 callers each. | **Confirmed.** |
| R1 | Fan-out over-engineered for this workload | Only 15% of refs hit fan-out at all. Even fan-out refs took 20-37 s — but their slow path is internal SS retries, not fan-out infrastructure overhead. | **Partial** — fan-out isn't the bottleneck, but it's also not "wasted infrastructure" since it's the only thing that distinguishes "tried everywhere" from "tried SS once". Keep. |
| R2 | Move SS into fan-out | Would only matter if SS-first attempt is slow on the miss path. Data shows SS-first IS slow on the miss path (because of retries), so moving SS into fan-out wouldn't help — the slow SS attempt would still be there. | **Refuted** — does not address root cause. |
| R3 | Refactor `_verify_arxiv_parallel` to genuine early-exit | Sample size too small. | **Defer** — not data-supported either way. |

### What this means for action priority

If we cap SS Phase 2 retries from 3 → 1, the rough latency impact:
- For the 4 worst refs (~43-48 s each): each could drop to ~13-15 s (one retry only).
- Cumulative wall-clock savings: ~30-35 s × 4 = ~120-140 seconds out of 687 s total.
- New estimated total wall-clock: ~550 seconds (a 20% drop).
- New estimated p95: ~15 s (down from 43 s, a 65% drop).
- p50 unchanged (it's already on the fast path).

The fan-out simplification (R1) would not change p95 — those slow refs don't
hit fan-out. Skip it.

The IdentityResolver gate tightening (I2) is a **correctness** fix, not a
latency fix. Do it because ref #29-style false-positive risk is real, not
because it would speed anything up.

## 1. Current topology

`verify_reference` orchestrates four phases (`_verify_reference_core`,
`enhanced_hybrid_checker.py:1484-1742`):

```
Phase 1  ── if is_arxiv:
              _verify_arxiv_parallel (2-way: arxiv_citation + SS, always wait both)
              if miss → iterate local DBs serially
            else:
              iterate local DBs serially
              _verify_non_arxiv_parallel
                ├─ SS serial (skipped if local_s2 said not_found)
                └─ Fan-out 5-way: crossref + openalex + dblp + acl_anthology + cn_papers
                                  (as_completed + cancel + shutdown(wait=False))
                                  + IdentityResolver gate on each completion
                └─ arxiv title search (serial fallback)
                └─ openreview (conditional, serial)

Phase 2  ── Retry failed APIs (skipped if local_s2 said not_found)
              other APIs: 1 retry each with jittered backoff
              SS: 3 retries with exponential backoff (1.5×)

Phase 3  ── Best-of-incomplete fallback (crossref > openalex)

Phase 4  ── WebPageChecker for refs with cited URLs (serial)
```

### 1a. Per-API concurrency caps (`__init__`, line 217-226)

| API | Semaphore | Note |
|---|---|---|
| arxiv_citation | 2 | Upstream 3-second rate gap |
| semantic_scholar | 3 | Moderate parallelism |
| crossref | 3 | |
| openalex | 3 | |
| dblp / openreview / acl_anthology | 2 each | |
| cn_papers | 2 | Fans out internally to 2 upstreams |
| local_* | 100 | Effectively unlimited |

Single-ref benchmark won't exercise these. They matter for bulk mode and for
preventing per-API thundering herd.

## 2. Strengths

### S1. `_verify_non_arxiv_parallel` fan-out is correctly implemented

Lines 919-1050:

- `ThreadPoolExecutor` constructed without `with` so we can cancel mid-flight.
- `as_completed` yields in completion order — first acceptable hit wins.
- `_is_identity_acceptable` runs on every completion before accepting.
- `pool.shutdown(wait=False)` returns immediately; cancelled futures don't block.
- `complete_but_unacceptable` list preserves priority-ordered tiebreaker for the
  "no acceptable result" path (F-03 fix: surfaces "found but rejected" in
  `failed_apis`).

This is textbook stop-on-first-good-result. The fan-out path is the one place
the parallel design genuinely earns its keep.

### S2. Local-DB-said-no short-circuits remote retries

Lines 1582-1583 + line 859-872 (`skip_ss=db_not_found`):

If the 233M-paper local Semantic Scholar DB returned `not_found`, we skip
both SS (line 859) and Phase 2 retries (line 1582). Rationale: a paper that
isn't in S2's 233M corpus almost certainly isn't on the SS API either, and
retrying throttled APIs is the primary cause of timeouts.

This is a smart heuristic and likely accounts for substantial p95 reduction
when local DB is present.

### S3. F-03/F-05/F-08/F-09/F-10 fixes are well-placed

Recent silent-failure audit fixes:
- F-03 (line 1027-1045): identity-rejected candidates surface in `failed_apis`.
- F-05 (line 1714-1727): WebPageChecker exception → recorded in `failed_apis`.
- F-08 (line 659-678): `_verify_arxiv_parallel` defensively catches
  `(Exception, CancelledError)` to avoid `check_failed` leaks.
- F-09 (`identity_resolver.py:452-455`): malformed candidates logged at DEBUG
  instead of crashing resolve.
- F-10 (line 826-833): identity resolver exceptions logged at WARNING.

These are correct fixes. No regressions.

### S4. Per-thread isolation via `threading.local()` (semantic_scholar)

The fan-out depends on each checker being thread-safe under concurrent calls.
`semantic_scholar.py` uses `threading.local()` for Session state — that's a
prerequisite for `_verify_non_arxiv_parallel` to be correct. Verified during
the silent-failure audit.

## 3. Issues / risks

### I1. `_verify_arxiv_parallel` is not actually parallel-with-early-exit

Lines 638-722:

```python
with ThreadPoolExecutor(max_workers=2, thread_name_prefix="HybridAPI") as pool:
    if self.arxiv_citation:
        futures['arxiv_citation'] = pool.submit(...)
    if self.semantic_scholar:
        futures['semantic_scholar'] = pool.submit(...)
# ← pool.shutdown(wait=True) here. Both futures complete before exit.

for name, future in futures.items():
    if future.cancelled():
        continue
    try:
        verified_data, errors, url, success, ... = future.result()
```

The `with` block exits BEFORE the for-loop runs. `ThreadPoolExecutor.__exit__`
calls `shutdown(wait=True)`. So both futures always run to completion. There
is no early exit; latency is always `max(arxiv_time, ss_time)`.

**Why this may be acceptable**: the design intent is to MERGE arxiv (authoritative
for authors/title) with SS (authoritative for venue/DOI). The `_merge_arxiv_with_semantic_scholar`
call on line 712 only runs when BOTH succeeded. So we genuinely want both
results, not the first one.

**Why it's still a problem**:
1. The docstring says "running ArXiv citation + Semantic Scholar in parallel" — true
   in submission, but misleading on latency. There IS parallelism, just no early exit.
2. The `future.cancelled()` and `(Exception, CancelledError)` catch (F-08) is
   defensive but cannot fire — cancellation never happens in this method.
3. When SS is much slower than arxiv (typical: ss=2.5s, arxiv=0.8s), we pay
   `max() = 2.5s` even when arxiv's result alone would be perfectly verified.

**Fix options**:
- **(A)** Rename `_verify_arxiv_with_ss_merge` and remove F-08's `future.cancelled()`
  precheck (it's dead code by construction). Document that the merge is mandatory.
- **(B)** Refactor to as_completed + early-exit when arxiv arrives first WITHOUT
  errors that would benefit from SS venue data. Saves ~1.5-2s on ~50% of arxiv refs.
  Cost: more complex orchestration.
- **(C)** Submit SS only when arxiv result has errors that SS venue data could resolve
  (lazy SS). Lowest cost; loses the venue annotation on clean arxiv hits.

Pick (A) for now if benchmark shows arxiv-path p50 ~= ss_time. Pick (C) for
the cleanest design if smoke shows SS is rarely needed for the merge.

### I2. IdentityResolver gate is asymmetrically applied

Where it runs:
- ✅ `_verify_non_arxiv_parallel` fan-out completions (line 988)
- ❌ `_verify_non_arxiv_parallel` SS-first serial attempt (line 859-872)
- ❌ `_verify_arxiv_parallel` (both arxiv_citation and SS)
- ❌ Local DB hits (line 1516-1525 for arxiv path, 1545-1553 for non-arxiv)
- ❌ Phase 2 retries (line 1617-1647)
- ❌ Phase 4 WebPageChecker

This means:
- SS can return wrong-paper matches and they pass straight through. The
  `_is_data_complete` check (line 863) is much weaker than IdentityResolver
  — only checks "if cited authors, then found authors". Doesn't check
  first-author overlap, title hard floor, short-title supporting evidence.
- Local DB hits trust the underlying find_best_match logic. PR-23
  (`identity_resolver` extraction) already pushed the gate down into
  find_best_match, so local DBs should be OK — but worth verifying.
- Phase 2 retries can win with the same wrong-paper match SS originally returned.

**Recommended fix**: route all "I have a `verified_data` candidate" branches
through `_is_identity_acceptable` before returning. Two-line addition per branch:

```python
if success and self._is_identity_acceptable(cited_for_resolver, verified_data):
    return (verified_data, errors, url), {}
```

For local DB hits, optional: trust the underlying find_best_match check
(currently goes via `IdentityResolver` in PR-23 path), but explicitly assert
this in a test so the contract is enforced.

### I3. Phase 2 SS retry budget is generous (potential p99 driver)

Lines 1598-1647:

For Semantic Scholar specifically:
- Initial retry: delay = 1 s (base) + ±25% jitter → ~0.5-1.25 s sleep
- Additional retry 1: delay = 1 × 1.5 = 1.5 s + jitter → ~1.1-1.9 s sleep
- Additional retry 2: delay = 1 × 1.5² = 2.25 s + jitter → ~1.7-2.8 s sleep
- Additional retry 3: delay = 1 × 1.5³ = 3.375 s + jitter → ~2.5-4.2 s sleep

Max accumulated retry sleep for SS alone (if all 4 attempts fail): **~6.5-10 s**.
Plus the actual API call time per retry (typically 1-3 s if it eventually responds).

When SS is rate-limited mid-batch, this single ref can take 15+ seconds. This
will dominate p95 / p99.

**Recommended fix**:
- Cap SS retries at 1 (line 1627-1647 removal) when running interactively (single
  ref through WebUI). Keep 3 retries for batch mode where total throughput matters
  more than tail latency.
- Add a per-checker timeout budget: if total retry sleep > 4 s, abort and let
  Phase 3 incomplete fallback take over.
- Make retry behavior configurable via constructor arg so WebUI defaults differ
  from CLI bulk defaults.

This change is the most likely lever to move p95 down by 50-70% based on the
current backoff math.

### I4. `_is_data_complete` is too weak as a gating signal

Line 469-492:

```python
def _is_data_complete(self, verified_data, reference):
    cited_authors = reference.get('authors', [])
    found_authors = verified_data.get('authors', [])
    if cited_authors and not found_authors:
        return False
    return True
```

That's it. Considers a payload "complete" as long as the candidate has
*some* author field populated, regardless of whether those authors match.
This is the only gate on the SS-first happy path (line 863).

Real-world failure mode: SS returns a paper with the same title prefix
but a completely different author list ⇒ `_is_data_complete` returns True
⇒ we accept and return, no IdentityResolver gate runs. The downstream
post-processing (`_postprocess_verification`, `_check_arxiv_id_mismatch`) may
catch this for arxiv references but not for non-arxiv refs.

**Recommended fix**: rename `_is_data_complete` → `_has_minimal_shape` (more
honest), and require IdentityResolver to gate the SS-first path on top of it.

### I5. Dead / near-dead code (verified by grep, not speculation)

- **`HybridReferenceChecker` alias** (line 1878): **0 callers in the fork**.
  Every callsite uses the canonical `EnhancedHybridReferenceChecker(`
  (8 callsites in backend, benchmark, tests, refchecker.py). Safe to delete.
- **`_should_try_doi_apis_first`** (line 459-467): **0 callers** anywhere.
  Heuristic was defined but never wired into `_verify_reference_core`.
  Safe to delete.
- **`compare_authors`** (line 1870-1875): **0 callers on the hybrid checker
  instance**. The grep hits (`openalex.py:408`, `crossref.py:440`) are
  `self.compare_authors` on those respective checker classes, not on
  `EnhancedHybridReferenceChecker`. Safe to delete.
- **`log_performance_summary`** (line 1845-1857): has **1 caller**
  (`refchecker.py:1219-1221`) but the body is gated on `self.debug_mode`,
  which defaults to `False` in `__init__` and is **never set to `True`** by
  any caller of `EnhancedHybridReferenceChecker(...)` (grep `debug_mode=True`
  only finds calls to `extract_bibliography`, a different method on a
  different class). Net effect: the call is a no-op. Either:
  - delete the method body and let `hasattr` return False, OR
  - thread `debug_mode` from the API/CLI flag so the summary is actually visible.
- **`get_performance_stats`** (line 1816-1843): **alive**. Called from
  `refchecker.py:1239` and `test_arxiv_citation_integration.py:250`. Keep.
- **`normalize_paper_title`** (line 1859-1868): **alive**. Called from
  `refchecker.py:2967, 3106, 3107`. Keep.

Action: low-risk diff — delete the three confirmed-dead items in a single
follow-up commit (`HybridReferenceChecker` alias,
`_should_try_doi_apis_first`, `EnhancedHybridReferenceChecker.compare_authors`).
Tests will still pass because no caller references them.

## 4. Recommendations

### Keep as-is

1. The 5-way fan-out in `_verify_non_arxiv_parallel` (lines 887-1050). It's
   the one place the parallel design pays off and it's correctly implemented.
2. The IdentityResolver hook inside the fan-out — that gate is the right
   defense against wrong-paper matches.
3. `pool.shutdown(wait=False)` semantics — necessary so a cancelled future
   doesn't block return.
4. `_iter_local_db_checkers` + local-DB-said-no short-circuit (S2 strength).
5. Per-API semaphores (necessary for bulk mode).

### Simplify (low-risk)

1. **Apply IdentityResolver gate uniformly** (I2). Route every "I have a
   candidate" branch through `_is_identity_acceptable` before returning.
   Expected impact: prevents wrong-paper SS hits leaking through. Cost: ~5
   lines per branch.
2. **Rename `_verify_arxiv_parallel` → `_verify_arxiv_with_ss_merge`** (I1)
   if benchmark confirms we always want the merge. Remove the F-08
   `future.cancelled()` precheck since it's structurally unreachable.
3. **Strengthen `_is_data_complete`** (I4) — rename to `_has_minimal_shape`,
   or replace with `_is_identity_acceptable` everywhere.
4. **Cap SS Phase 2 retries** (I3) — at minimum, make the count configurable
   via constructor argument so the WebUI can opt into 1 retry for low p95.
5. **Sweep dead code** (I5) — verified 0-caller items:
   `HybridReferenceChecker` alias, `_should_try_doi_apis_first`,
   `EnhancedHybridReferenceChecker.compare_authors`. Plus the no-op-in-practice
   `log_performance_summary` (either delete or actually plumb `debug_mode`).

### Refactor only if benchmark confirms

1. **"Race ordered subset" in `_verify_non_arxiv_parallel`**: fire only
   crossref + openalex first (the two highest-hit-rate APIs after SS); only
   serially fall back to dblp/acl/cn if both miss. Lower thread count, lower
   429 thundering herd. Worth it only if benchmark shows dblp/acl/cn rarely
   contribute the winning result.
2. **Move SS into the fan-out**: skip the serial SS-first attempt and put SS
   into the 6-way fan-out. Saves the ~2 s SS attempt on the 8% miss path at
   the cost of one extra thread for the 92% hit path. Worth it only if
   benchmark shows the SS-first attempt is the median bottleneck.
3. **Convert `_verify_arxiv_parallel` to genuine early-exit**: only worth
   doing if benchmark shows the SS attempt is wasted on arxiv refs that
   arxiv_citation already covered cleanly.

## 5. Verification checklist — answered by section 0

Section 0 now answers most of what this checklist was designed to test. The
remaining gaps to instrument before the next benchmark:

| Gap | Why it matters |
|---|---|
| `self._fanout_cancelled_count` counter (Lock-guarded; increment when a future is cancelled after acceptance) | Quantifies whether `pool.shutdown(wait=False)` early-exit is actually firing. Current benchmark cannot distinguish "we cancelled 4 of 5 futures and returned in 200 ms" from "we waited for all 5". |
| `self._identity_rejected_count` counter (Lock-guarded; increment when `_is_identity_acceptable` returns False) | Quantifies how often the IdentityResolver gate rejects a candidate that `_is_data_complete` accepted. If > 10% of fan-out wins are gated out, the gate is doing real work. |
| Per-checker total time (`_api_total_time` is already accumulated, but not exported in the bench report) | Confirm SS dominates total wall-clock, not fan-out. |

Add these two lock-guarded counters during the I3 fix commit and re-run the
bench to validate the retry-cap impact.

## 6. Open questions

1. **Is the "SS succeeds ~92% of the time" comment (line 855) based on
   measured data or assumption?** If measured, when, and on what corpus?
   The whole design pivot to "SS first, fan-out only on miss" depends on
   this number being right.
2. **Does bulk mode actually saturate the per-API semaphores?** If concurrent
   refs are < 3 in practice, the semaphores are decorative and add no
   throughput.
3. **Is Phase 4 WebPageChecker exercised in production?** It's a heavyweight
   fallback (HTML scraping). If hit rate is near zero, the maintenance cost
   may not be justified.
4. **What's the actual contribution of `cn_papers`?** It short-circuits to
   None for non-Chinese refs, so for English-only corpora it's free; but
   for benchmarks with mixed input it occupies a fan-out slot.
5. **The `_handle_arxiv_result` short-circuit (line 724-769)** flags an arxiv
   URL pointing to a different paper as unverified. Does that path run AFTER
   `_verify_arxiv_parallel` returns or only on the serial fallback? Re-read
   line 1511-1512 says it runs on any `_verify_arxiv_parallel` result. OK.
6. **Why does Phase 2 retry only re-fire `failed_apis` and not also re-attempt
   the IdentityResolver-rejected candidates?** A retry won't produce a
   different paper, so retrying SS that returned wrong-paper is wasted. Could
   skip retries when the prior outcome was `'identity_rejected'`.

## 7. Conclusion (data-grounded)

Three categories of work, in priority order:

### A. Latency lever (single highest-impact)

**Cap SS Phase 2 retries from 3 → 1.** Expected p95 drop: 43 s → ~15 s
(65% improvement). Expected total wall-clock drop: 687 s → ~550 s (20%).
p50 unchanged. Single-file edit: lines 1627-1647 of `enhanced_hybrid_checker.py`.
Optional: make the retry count constructor-configurable so bulk mode can
keep the aggressive default and WebUI can opt into the low-latency mode.

### B. Correctness fixes (low-risk, no perf cost)

1. **Tighten IdentityResolver gate** (I2). Apply `_is_identity_acceptable`
   on every "I have a candidate" branch, not just the fan-out path. Especially
   the SS-first happy path. ~5 lines per branch, no perf cost (the resolver
   is local CPU work, microseconds).
2. **Strengthen `_is_data_complete`** (I4). Either rename to honestly
   reflect "minimal shape check", or replace with `_is_identity_acceptable`.
3. **Delete confirmed-dead code** (I5). One-commit sweep:
   `HybridReferenceChecker` alias, `_should_try_doi_apis_first`,
   `EnhancedHybridReferenceChecker.compare_authors`. Either fix or delete
   `log_performance_summary`.

### C. Observability (enables future tuning)

1. Add `_fanout_cancelled_count` and `_identity_rejected_count` counters
   (lock-guarded; tiny perf impact). Export via `get_performance_stats`.
2. Add `_api_total_time` and `_api_sem_wait_time` to the bench report so
   future runs can pinpoint which API contributes the bulk of wall-clock.

### What we explicitly defer (data does not support)

- **R1** (race-ordered fan-out subset): only 6/39 refs touched fan-out, and
  their slow paths are inside SS retries, not fan-out infrastructure. Skip.
- **R2** (move SS into fan-out): would not address Phase 2 retry latency.
- **R3** (refactor `_verify_arxiv_parallel`): sample size of 2 arxiv-path
  refs is too small. Defer until a future bench has more arxiv-only data.

### Sequence of follow-up commits

1. `perf(hybrid): cap SS Phase 2 retries; expose retry count as ctor arg`
2. `fix(hybrid): apply IdentityResolver gate on SS-first happy path`
3. `chore(hybrid): drop confirmed-dead code (alias, doi-first heuristic, compare_authors)`
4. `feat(hybrid): observability counters for fan-out cancel + identity reject`
5. Re-run bench, append updated `docs/perf-baseline.md`, confirm p95 drop.

—

Generated: 2026-05-26. Reviewer: Claude (Sonnet, with PROJECTS.md context).
Source files reviewed: `enhanced_hybrid_checker.py` (1879 LOC),
`identity_resolver.py` (522 LOC). Empirical baseline: `docs/perf-baseline.md`
(2026-05-26 10:52 UTC, 39 refs, SS key set, FlClash proxy).

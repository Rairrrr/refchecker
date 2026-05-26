# Silent failure audit — RefChecker no-LLM critical paths

> Source: background `silent-failure-hunter` sub-agent run, 2026-05-26. The agent
> verified every line number against the actual source. Severity levels are
> conservative: CRITICAL only when a silent failure would produce a wrong
> verification verdict.

## Summary

**Files audited**

| File | Lines |
|------|-------|
| `src/refchecker/checkers/semantic_scholar.py` | 1 395 |
| `src/refchecker/checkers/enhanced_hybrid_checker.py` | 1 808 |
| `src/refchecker/core/identity_resolver.py` | 512 |
| `backend/refchecker_wrapper.py` | 1 803 |
| `backend/main.py` | region 1 220–1 500 |

**Total findings: 3 CRITICAL · 5 WARNING · 3 INFO**

**Top 3 most concerning**

1. `semantic_scholar.py` fast-path helpers (lines 300–317 + 335–355) — 429 and network errors return `None` without setting `_api_failed`. The hybrid checker can't distinguish "throttled" from "genuinely not found" and skips Phase 2 retry. A real paper that Semantic Scholar knows about silently becomes 无法核实 during a rate-limit window.
2. `semantic_scholar.py` `_get_paper_from_arxiv_api` (1308–1366) — one bare `except Exception → return None` absorbs every network error, XML parse error, and 5xx. Same problem class: fabricated and real-but-unreachable both look identical to "paper not in ArXiv".
3. `enhanced_hybrid_checker.py` `_verify_non_arxiv_parallel` (985–994) — when DBLP / ACL Anthology / cn_papers returns a complete result that fails the identity resolver, the result is logged at DEBUG and silently dropped. Users cannot distinguish "fabricated citation" from "real paper with mislabelled metadata in DBLP".

---

## Findings

### F-01 — CRITICAL · semantic_scholar.py 300–317, 335–355

`_get_paper_by_arxiv_id_uncached` (line 311 unexpected-status, line 316 `RequestException`) and `_match_paper_by_title_uncached` (line 349 unexpected-status, line 354 `RequestException`) return `None` without setting `self._api_failed = True`. The authoritative helpers do — `_search_paper_uncached` at 227–229, `_get_paper_by_doi_uncached` at 280–282.

`verify_reference` reads `self._api_failed` at line 1084. When the fast paths fail silently, the flag stays False, the function reaches line 1088 and returns `(None, [], None)`. The hybrid checker at line 398 classifies this as `failure_type='not_found'` — **no retry triggered**.

**Worst case:** Real paper, transient 429 on the ArXiv-ID or title-match endpoint → reported 无法核实 with no signal it might recover.

**Fix:** Mirror the flag-set pattern from 227–229 / 280–282 in both fast-path helpers wherever they return `None` for any reason other than a genuine 404.

### F-02 — CRITICAL · semantic_scholar.py 1308–1366

`_get_paper_from_arxiv_api` wraps the entire body (request → raise_for_status → XML parse) in one `except Exception as e: logger.debug(...); return None`. No `_api_failed`. Network errors and XML parse errors are indistinguishable from "paper not in ArXiv".

**Worst case:** ArXiv 5xx during last-resort fallback → real ArXiv paper reported 无法核实, same as fabricated citation.

**Fix:** Split catches — `except requests.exceptions.RequestException` sets the flag, bare `except Exception` handles parse failures without the flag.

### F-03 — CRITICAL · enhanced_hybrid_checker.py 985–994

In `_verify_non_arxiv_parallel`, candidates that pass `_is_data_complete` but fail `_is_identity_acceptable` are appended to `complete_but_unacceptable` (line 964). The block at 985–994 logs which source "won" then falls out of the `if` block without returning, without appending to `failed_apis`, and without writing to `last_crossref_result` / `last_openalex_result`. **DBLP / ACL Anthology / cn_papers near-miss candidates are permanently lost.**

The final `unverified` error at 1666–1671 says "not found by any checker" — no mention that DBLP found a paper but the identity resolver rejected it.

**Worst case:** A citation whose title closely matches an unrelated paper in DBLP gets the generic "not found" error. Users cannot tell apart fabricated citations from real-but-mislabelled ones.

**Fix:** After the loop, append the best-rejected candidate to `failed_apis` with `failure_type='identity_rejected'` so `_build_unverified_error_details` mentions it.

### F-04 — WARNING · semantic_scholar.py 779–805

CorpusID lookup block: `except requests.RequestException` at line 800 → `break` on final attempt without setting `_api_failed`. Narrow impact (only triggers on references whose `url` contains `api.semanticscholar.org/CorpusID:`).

**Fix:** Before the `break` at line 803, add `self._api_failed = True; self._failure_reason = "rate_limited_or_timeout"`.

### F-05 — WARNING · enhanced_hybrid_checker.py 1663–1664

Phase 4 WebPageChecker `except Exception → logger.debug`. Failure not added to `failed_apis`; the unverified error detail at line 1670 omits it. Verdict stays honest (unverified), but debugging requires DEBUG-level logs.

**Fix:** Append `{'name': 'webpage', 'failure_type': 'other', ...}` to `failed_apis` before the debug log.

### F-06 — WARNING · refchecker_wrapper.py 1324–1326

`_extract_references_from_bibtex` outer `except Exception → return ([], None)`. A regression in the BibTeX parser silently falls back to PDF extraction. The regression stays invisible until a paper with no PDF fallback is encountered.

**Fix:** Emit a `"extracting"` progress event noting the parse failure so users (and tests) see the degradation.

### F-07 — WARNING · refchecker_wrapper.py 531–554

`_format_error_result` is missing the `"hallucination_assessment"` key that `_format_verification_result` always sets at line 525. All current consumers use `.get()` (safe), but the schema divergence is a latent `KeyError` trap for future consumers.

**Fix:** Add `"hallucination_assessment": None` to `_format_error_result`'s return dict at line 553.

### F-08 — WARNING · enhanced_hybrid_checker.py 651–652

`_verify_arxiv_parallel` iterates `futures.items()` calling `future.result()` without try/except. `CancelledError` from pool shutdown during SIGINT propagates to the sync wrapper and produces `status='error'` (`check_failed`) instead of `status='cancelled'`. No wrong "verified" verdict but counts are off under graceful shutdown.

**Fix:** Wrap `future.result()` as `_verify_non_arxiv_parallel` already does at 916–932.

### F-09 — INFO · identity_resolver.py 434–445

Malformed candidate entries silently skipped in `resolve()` with no log. Schema changes in upstream APIs that produce new response shapes would be invisible.

**Fix:** Add `logger.debug(...)` in the silent skip branch.

### F-10 — INFO · enhanced_hybrid_checker.py 799–804

`_is_identity_acceptable` `except Exception → return False` logged at DEBUG. Internal utility exceptions (e.g. Unicode normalization errors in `calculate_title_similarity`) are invisible in production without DEBUG logs.

**Fix:** Change `logger.debug` to `logger.warning`.

### F-11 — INFO · semantic_scholar.py 529–531

`_check_arxiv_version_update` returns `(errors, None)` for both "single version" and "version check network-failed". ArXiv HTML outages cause version-only errors to stay as hard errors instead of warnings.

**Fix:** Return a tri-state sentinel from `_get_latest_arxiv_version_number` to distinguish the two cases.

---

## Patterns observed

**A — Inconsistent `_api_failed` coverage in `NonArxivReferenceChecker`** The flag is set in only 2 of the 6 network-touching methods. Recommended refactor: a single `_make_request(endpoint, params, timeout, max_attempts)` helper that handles 429, network errors, and unexpected status uniformly, sets `_api_failed` on unrecoverable failure, returns `(response | None, failed: bool)`. All lookup methods delegate to it.

**B — `except Exception → return None/[]` without the flag** `_get_paper_from_arxiv_api` (F-02) and `_extract_references_from_bibtex` (F-06) use bare absorbing exceptions as their complete error strategy. Network exceptions should always be distinguishable from resource-not-found / parse-failed.

**C — `complete_but_unacceptable` results silently discarded** The parallel fallback finds identity-rejected results but never exposes them via `failed_apis`. A third failure category — "found but identity-rejected" — would let the UI distinguish "fabricated" from "metadata mismatch".

**D — Schema divergence between `_format_verification_result` and `_format_error_result`** Two parallel result-builders produce dicts with different keys. A shared `_make_result_skeleton(reference, index)` helper would enforce schema consistency at construction time.

---

## How to use this audit

- **Don't blanket-fix.** Each CRITICAL needs its own design discussion — F-03 in particular changes the error-detail UX.
- **F-07 is a 1-line fix.** Safest first commit.
- **F-01 + F-02 + F-04 share Pattern A.** Best addressed together via the suggested `_make_request` refactor rather than 4 spot fixes.
- **F-09 + F-10 are observability-only.** No verdict risk; can wait.

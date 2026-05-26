# refchecker_wrapper.py — LLM dead code audit
Generated: 2026-05-26
File: backend/refchecker_wrapper.py (LOC: 2082)

## Summary
- Total LLM-related references: 47 table entries (114 `rg` token matches in wrapper).
- Confirmed DEAD: 15 entries / ~326 LOC.
- LIVE shim (executes but no-ops under current `/api/check` contract): 23 entries.
- LIVE with side effects (concerning): 9 entries.
- Total LOC that could be removed: ~326 dead LOC now; ~365 LOC if also removing live schema/stat shims.
- Reachability assumption: `/api/check` drops LLM request fields, and `self.hallucination_verifier` is always `None` because construction is guarded by `if False`.
- Caveat: direct programmatic construction of `ProgressRefChecker(use_llm=True, llm_provider=...)` can still create an extraction LLM provider; this is separate from the disabled hallucination verifier.

## Table 1 — All LLM references (sorted by line number)
| Line | Symbol | Kind | Reachable? | Caller count | Upstream? |
|------|--------|------|-----------|--------------|-----------|
| 37 | `from refchecker.llm.base import create_llm_provider, ReferenceExtractor` | import | LIVE with side effects | `create_llm_provider`: 7; `ReferenceExtractor`: 3 | upstream |
| 40-48 | `hallucination_policy` imports | import | LIVE shim; most imported names only feed dead/shim code | `run_hallucination_check`: 16; `apply_hallucination_verdict`: 12 | upstream |
| 62-86 | `_llm_found_metadata_matches_citation()` / `hallucination_assessment` | function/read | LIVE shim; returns false unless result carries old assessment | function analog outside wrapper: 3 | fork-added |
| 119 | `_make_cli_checker(llm_provider)` | parameter | LIVE shim | external `_make_cli_checker`: 0 | upstream |
| 126 | `ReferenceExtractor(llm_provider)` | construction | LIVE with side effects if `llm_provider` is not `None` | `ReferenceExtractor`: 3 | upstream |
| 127 | `cli_checker.llm_enabled = bool(llm_provider)` | write | LIVE shim | external `_make_cli_checker`: 0 | upstream |
| 134-140 | `_extract_pdf_text_cli_style(..., llm_provider)` | parameter/pass | LIVE shim | external `_extract_pdf_text_cli_style`: 0 | upstream |
| 168-172 | `llm_provider`, `llm_model`, `api_key`, `endpoint`, `use_llm` | `__init__` params | LIVE protocol shim | `ProgressRefChecker`: 2; `run_check`: 6 | upstream |
| 182-185 | `hallucination_provider`, `hallucination_model`, `hallucination_api_key`, `hallucination_endpoint` | `__init__` params | LIVE protocol shim | `hallucination_provider`: 53; `hallucination_model`: 51 | upstream |
| 199-203 | `self.llm_provider`, `self.llm_model`, `self.api_key`, `self.endpoint`, `self.use_llm` | writes | LIVE protocol shim | external attr callers: 0 | upstream |
| 213 | `self.llm = None` | write | LIVE shim | external attr callers: 0 | upstream |
| 214-241 | `if use_llm and llm_provider: create_llm_provider(...)` | branch/call | LIVE with side effects if caller passes LLM config | `create_llm_provider`: 7 | upstream |
| 220-225 | `llm_model`, `api_key`, `endpoint` into `llm_config` | reads/pass | LIVE with side effects if branch is entered | see `llm_provider` counts | upstream |
| 226-239 | LLM provider logging | log | LIVE with side effects if branch is entered | n/a | upstream |
| 233 | `self.llm = provider` | write | LIVE with side effects if provider available | external attr callers: 0 | upstream |
| 244 | `self.hallucination_verifier = None` | write | LIVE shim; keeps attribute contract | `hallucination_verifier`: 1 | upstream |
| 245-250 | hard-disabled `if False` comment/guard | guard | LIVE shim; guard executes, body does not | n/a | fork-added |
| 252 | `HALLUCINATION_CAPABLE_PROVIDERS` import | import | DEAD (`if False`) | 5 | upstream body; guard fork-added |
| 253 | `LLMHallucinationVerifier` import | import | DEAD (`if False`) | 13 | upstream body; guard fork-added |
| 256-265 | `hallucination_*` / `llm_*` provider selection | reads | DEAD (`if False`) | see symbol counts | upstream body; guard fork-added |
| 273-278 | `LLMHallucinationVerifier(...)` | construction | DEAD (`if False`) | 13 | upstream body; guard fork-added |
| 279-289 | `verifier.cache_dir`, `self.hallucination_verifier = verifier` | writes/log | DEAD (`if False`) | `hallucination_verifier`: 1 | upstream body; guard fork-added |
| 506 | `hallucination_assessment = None` | write | LIVE shim; result schema compatibility | `hallucination_assessment`: 58 | fork-added |
| 526 | `"hallucination_assessment": hallucination_assessment` | result field | LIVE shim; emits null field | `hallucination_assessment`: 58 | fork-added |
| 568 | `llm_cache_identity_from_extractor(... self.llm ...)` | read/pass | LIVE shim; cache identity is default when no LLM | `llm_cache_identity_from_extractor`: 7 | upstream |
| 624 | `llm_available=bool(self.llm)` | read/pass | LIVE shim; false under `/api/check` | external attr callers: 0 | fork-added |
| 712 | `_extract_pdf_text_cli_style(..., self.llm)` | pass | LIVE shim; passes `None` under `/api/check` | external attr callers: 0 | upstream |
| 785 | `_extract_pdf_text_cli_style(..., self.llm)` | pass | LIVE shim; passes `None` under `/api/check` | external attr callers: 0 | upstream |
| 799 | `_extract_pdf_text_cli_style(..., self.llm)` | pass | LIVE shim; passes `None` under `/api/check` | external attr callers: 0 | upstream |
| 828 | `_make_cli_checker(self.llm)` | pass | LIVE shim; no LLM extractor when `self.llm is None` | external `_make_cli_checker`: 0 | upstream |
| 879 | "will try LLM extraction" message | string/log | LIVE shim; misleading if `self.llm is None` | n/a | fork-added |
| 886 | `_make_cli_checker(self.llm)` | pass | LIVE shim | external `_make_cli_checker`: 0 | upstream |
| 917 | "No LLM or GROBID available..." message | string | LIVE shim; can surface stale Settings/API-key guidance | n/a | fork-added |
| 923-924 | `if self.llm ... set_extraction_method('llm')` | branch/write | LIVE with side effects if caller enables extraction LLM | external attr callers: 0 | upstream |
| 1181 | `_make_cli_checker(self.llm)` | pass | LIVE shim | external `_make_cli_checker`: 0 | upstream |
| 1207 | "Extracting references via LLM..." progress text | string/event | LIVE shim; can emit if CLI parser reports chunks | n/a | upstream |
| 1235-1239 | LLM quota/API-key error messages | branch/string | LIVE shim; only on parser exception text | n/a | upstream |
| 1255 | extraction_method includes `'llm'` | docstring/schema | LIVE shim | n/a | upstream |
| 1258 | `_make_cli_checker(self.llm)` | pass | LIVE shim | external `_make_cli_checker`: 0 | upstream |
| 1271-1305 | `if ... and self.llm` LLM fallback for BBL parsing | branch/call | LIVE with side effects if extraction LLM exists | external attr callers: 0 | upstream |
| 1399-1407 | `_standard_refcheck_for_hallucination()` | method | DEAD in current flow; only used by dead hallucination paths | external callers: 0 | upstream |
| 1424-1467 | `_pre_screen_hallucination()` | method | DEAD in current flow; only called under `if self.hallucination_verifier` | external callers: 0 | upstream |
| 1452 | `should_defer_likely_to_llm(...)` | call | DEAD via dead method | 4 | upstream |
| 1460 | `llm_client=self.hallucination_verifier` | pass | DEAD via dead method | `hallucination_verifier`: 1 | upstream |
| 1481 | `_llm_found_metadata_matches_citation(result)` | call | LIVE shim; affects stats only for old assessment-bearing records | function analog outside wrapper: 3 | fork-added |
| 1506-1515 | `hallucination_check_pending` / `hallucination_assessment` in stats | reads | LIVE shim; pending is never set by current wrapper | pending: 1; assessment: 58 | fork-added |
| 1557-1603 | `_run_hallucination_check_sync()` | method | DEAD in current flow; only scheduled under dead verifier branch | external callers: 0 | upstream |
| 1574-1578 | `run_hallucination_check(... self.hallucination_verifier ...)` | call/pass | DEAD via dead method; callee itself is no-LLM shim | `run_hallucination_check`: 16 | upstream |
| 1595-1601 | `apply_hallucination_verdict(... self.hallucination_verifier ...)` | call/pass | DEAD via dead method | `apply_hallucination_verdict`: 12 | upstream |
| 1814-1817 | `is_pending_hallucination_check = self.hallucination_verifier and ...` | branch/read | LIVE shim; always false, short-circuits `has_real_raw_errors` | `has_real_raw_errors`: 3 | upstream |
| 1874-2050 | deferred hallucination phase | block | DEAD (`self.hallucination_verifier` always `None`) | external callers: 0 | upstream |
| 1893, 1910, 1940, 1981, 2000 | `hallucination_check_pending` writes | writes | DEAD inside deferred phase | pending: 1 | upstream |

## Table 2 — Callers OUTSIDE the wrapper that touch these symbols
| File | Line | Symbol | Why it matters |
|------|------|--------|----------------|
| `backend/main.py` | 1193-1200 | `/api/check` `llm_*`, `hallucination_*`, `api_key` form fields | Backward-compatible request shape; fields are accepted so stale clients do not 422. |
| `backend/main.py` | 1232-1260 | deprecated LLM field drop | Current no-LLM contract is enforced before wrapper construction. |
| `backend/main.py` | 1394-1402 | `run_check(... hallucination_*)` | Passes sanitized `None` values from `/api/check` into background runner. |
| `backend/main.py` | 1431-1442 | `run_check` signature | Keeps legacy LLM parameters alive across all check entry points. |
| `backend/main.py` | 1540-1558 | `ProgressRefChecker(...)` | Main wrapper construction site; passes LLM and hallucination kwargs. |
| `backend/main.py` | 2310-2318 | `run_check` from recheck path | Legacy path passes `use_llm=True`; could still activate extraction LLM if provider values survive. |
| `backend/main.py` | 2532-2540 | `run_check` from batch JSON path | Batch path still resolves/passes LLM and hallucination fields. |
| `backend/main.py` | 2781-2789 | `run_check` from batch form path | Same legacy protocol surface as batch JSON path. |
| `backend/main.py` | 2993-2995 | `run_check(..., True, ...)` from batch recheck | Explicit `use_llm=True`; concerning for Group C extraction if paired with provider. |
| `backend/models.py` | 21-23 | `llm_provider`, `llm_model`, `use_llm` | Request model defaults remain LLM-shaped. |
| `backend/models.py` | 91-92 | `llm_provider`, `llm_model` | History/result model still carries LLM provider metadata. |
| `backend/database.py` | 212, 227, 288 | `hallucination_assessment`, `hallucination_check_pending` | Stored result/status computation still understands old hallucination fields. |
| `backend/database.py` | 395-398, 515-518 | `llm_provider`, `hallucination_provider`, models | DB schema keeps legacy columns. |
| `backend/database.py` | 829-861 | `create_pending_check(... hallucination_*)` | History write API still accepts hallucination metadata. |
| `src/refchecker/core/hallucination_policy.py` | 1245-1281 | `run_hallucination_check(... llm_client, web_searcher)` | LIVE shim: it receives clients but immediately overwrites them with `None`. |
| `src/refchecker/core/hallucination_policy.py` | 1817, 1867, 1885, 1910, 1984 | `hallucination_assessment` writes | Shared policy can still stamp assessments when called by CLI/bulk paths. |
| `src/refchecker/core/refchecker.py` | 306-345 | `LLMHallucinationVerifier` construction | CLI/core path still has live upstream hallucination verifier code. |
| `src/refchecker/core/refchecker.py` | 7480, 7592 | hallucination assessment methods | CLI/core continues to expose hallucination routines. |
| `src/refchecker/core/bulk_pipeline.py` | 842, 1422-1499 | async hallucination assessment | Bulk pipeline still has upstream hallucination flow. |
| `src/refchecker/core/report_builder.py` | 131-143, 177, 234, 370, 403 | `hallucination_assessment` | Reports still render/merge legacy assessments. |
| `src/refchecker/utils/cache_utils.py` | 112-121 | `llm_cache_identity_from_extractor` | Wrapper cache identity depends on extraction LLM provider when present. |

## Table 3 — Cleanup candidates ranked by safety
### Tier 1 — Safe to delete (DEAD, no external callers, fork-added)
- None in the strict sense. Most dead wrapper code is upstream surface, not fork-added.

### Tier 2 — Safe to delete but need shim (DEAD, external callers expect attribute to exist as None / no-op method)
- Keep `self.hallucination_verifier = None` at line 244; delete the guarded body at lines 245-291 only if upstream merge compatibility is no longer valued.
- Delete `_standard_refcheck_for_hallucination()` at lines 1399-1407 only after deleting both hallucination helper methods that reference it.
- Delete `_pre_screen_hallucination()` at lines 1424-1467 only after deleting the deferred phase at lines 1874-2050.
- Delete `_run_hallucination_check_sync()` at lines 1557-1603 only after deleting the deferred phase at lines 1874-2050.
- Delete the deferred hallucination phase at lines 1874-2050; it is unreachable while `self.hallucination_verifier is None`.
- After the above, narrow the import block at lines 40-48 to only `count_raw_errors`, unless other live code still needs the removed names.

### Tier 3 — Keep verbatim (upstream surface — deleting would create merge conflicts on every upstream pull)
- Lines 245-291: upstream `origin/main` has the same verifier initialization body without the `if False` guard; only the guard/comment is fork-added.
- Lines 1399-1467, 1557-1603, 1874-2050: these match the upstream WebUI hallucination flow shape and are likely high-conflict if upstream continues changing hallucination behavior.
- Lines 37, 119-140, 213-241, 712/785/799/828/886/1181/1258/1271-1305: upstream extraction-LLM compatibility surface.

### Tier 4 — Live shim, decide later (executes but harmless; cleanup is cosmetic only)
- Lines 62-86 and 1481: LLM-found metadata stat override for legacy records.
- Lines 506 and 526: `hallucination_assessment: None` emitted in every result.
- Lines 568, 624, 712, 785, 799, 828, 886, 1181, 1258: pass `self.llm` through CLI-compatible parsing helpers; no LLM when `self.llm is None`.
- Lines 1506-1515: stats logic handles pending hallucination fields that current wrapper never sets.
- Lines 879, 917, 1207, 1235-1239: stale LLM-facing UI/progress/error strings.

## Recommended cleanup PR split
- Title: Remove unreachable deferred hallucination phase from WebUI wrapper
  - Files touched: `backend/refchecker_wrapper.py`
  - Estimated LOC removed: ~177
  - Risk: medium — removes dead code, but it is upstream-shaped and may affect future merges.
  - Tests that should run as gate: `pytest tests/contract/ tests/concurrency/ -v`; targeted WebUI wrapper tests if present.

- Title: Remove unused WebUI hallucination helper methods
  - Files touched: `backend/refchecker_wrapper.py`
  - Estimated LOC removed: ~102
  - Risk: medium — helpers have no external callers, but share names and semantics with upstream.
  - Tests that should run as gate: `pytest tests/contract/ tests/concurrency/ tests/unit/test_hallucination_policy.py -v`.

- Title: Collapse wrapper hallucination result shims
  - Files touched: `backend/refchecker_wrapper.py`, possibly `backend/database.py`, frontend status helpers
  - Estimated LOC removed: ~35 in wrapper; more outside wrapper if schema/status handling is also removed
  - Risk: high — stored history/report code still reads `hallucination_assessment` and `hallucination_check_pending`.
  - Tests that should run as gate: `pytest tests/contract/ tests/unit/test_result_display_logic.py tests/unit/test_history_stats_recompute.py -v`; frontend status tests.

- Title: Disable or remove extraction LLM path from WebUI wrapper
  - Files touched: `backend/refchecker_wrapper.py`, `backend/main.py`, `backend/models.py`
  - Estimated LOC removed: ~80 in wrapper; larger protocol cleanup outside wrapper
  - Risk: high — unlike hallucination verifier code, extraction LLM can still be live for direct/recheck/batch paths.
  - Tests that should run as gate: `pytest tests/contract/ tests/concurrency/ tests/unit/test_upload_limits.py -v`; add a no-extraction-LLM contract first.

## Open questions
- Should no-LLM mean no hallucination verifier only, or also no LLM-assisted reference extraction? Wrapper Group C can still create `self.llm` if constructed with `use_llm=True`.
- Are batch/recheck paths intended to obey the same deprecated-field drop as `/api/check`? Current `backend/main.py` still has legacy LLM plumbing there.
- Is upstream merge compatibility still a hard requirement? If yes, keep the `if False` verifier body; if no, lines 245-291 are the first obvious deletion.
- Should persisted history remain backward-compatible with old `hallucination_assessment` records? Removing live shims depends on this answer.
- Should report/bulk/CLI hallucination code remain out of scope for the product stance, or should no-LLM become a repository-wide contract?

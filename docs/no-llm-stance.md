# No-LLM stance — architectural diff vs upstream

This fork of [markrussinovich/refchecker](https://github.com/markrussinovich/refchecker) replaces every LLM call in the verification flow with deterministic database checks. This document explains **why**, **what was changed**, and **how to re-enable LLM if you fork downstream**.

---

## Why

Upstream RefChecker uses LLMs in three places:

1. **Reference extraction** — an LLM parses bibliographies from PDFs and arbitrary text
2. **Hallucination verification** — an LLM searches the web to confirm/refute references the database step couldn't decide on
3. **Field-level verdicts** — the LLM-found metadata can override database matches

This is sensible if you trust LLMs. The problem this fork solves: **the typical user comes to RefChecker precisely *because* they were given citations by an LLM they don't trust**. Using a different LLM to verify the first LLM's output is circular — the second model can hallucinate too, and worse, it can confidently bless a fabricated reference because the title sounds plausible.

The fork's stance, stated bluntly:

> If you trusted the LLM, you wouldn't be here.

So every LLM call gets removed from the verification path. When the database step can't decide, the tool **honestly displays ❓ 无法核实** instead of asking another model to guess.

---

## What was changed (per architectural layer)

### Layer 1 — wrapper construction (`backend/refchecker_wrapper.py`)

| Upstream | This fork |
|----------|----------|
| `LLMHallucinationVerifier(...)` constructed whenever `cache_dir` or `hallucination_provider` is set | Construction wrapped in `if False:` — never runs |
| `self.hallucination_verifier` is a usable object | `self.hallucination_verifier` is permanently `None` |
| Deferred hallucination phase: ~177 LOC checks `_raw_errors` and routes through `run_hallucination_check(... self.hallucination_verifier ...)` | Entire deferred phase deleted (~280 LOC including helper methods) |
| Extraction LLM provider created if `use_llm and llm_provider` | Same — but `use_llm` is forced to `False` upstream by `run_check()`'s chokepoint, so this never runs |

The two `if False:` guards + the `self.hallucination_verifier = None` sentinel are kept *verbatim* from upstream so future merges from `markrussinovich/refchecker` produce small diffs instead of conflicts on every pull.

### Layer 2 — request entrypoints (`backend/main.py`)

`run_check()` itself is the chokepoint: every endpoint that schedules a check ultimately calls `run_check(...)`. At the top of `run_check()`:

```python
async def run_check(session_id, check_id, ..., llm_provider, llm_model, ...):
    # No-LLM contract chokepoint — every caller's LLM args are dropped here
    if llm_provider is not None or use_llm is True or ...:
        logger.debug("run_check: dropped legacy LLM args from caller ...")
    llm_provider = None
    llm_model = None
    api_key = None
    endpoint = None
    use_llm = False
    hallucination_provider = None
    ...
```

Belt + suspenders + canary:

1. **Belt** — the chokepoint above silently sanitises any caller
2. **Suspenders** — all 5 known callsites (`/api/check`, `/api/recheck/{check_id}`, `/api/check/batch` URL & file, `/api/recheck/batch/{batch_id}`) pass literal `None` / `False` directly, never a variable reference
3. **Canary** — `tests/contract/test_no_llm_callsites.py` walks `main.py`'s AST and fails CI if any future callsite passes anything other than literal `None`/`False`

### Layer 3 — `/api/llm-configs/*` endpoint group

Upstream exposes 7 endpoints for managing LLM provider configs, including `/api/llm-configs/validate` which makes real test calls to OpenAI / Anthropic / Google with user-supplied keys (i.e. it's a server-side LLM proxy). All 7 endpoints now return:

```http
HTTP/1.1 410 Gone
Content-Type: application/json

{ "detail": "LLM configuration is not supported in this fork. ..." }
```

Function signatures are preserved for upstream merge safety; the original bodies of `validate_llm_config` and `list_llm_models` are kept after the `raise` as commented-out dead code.

### Layer 4 — request/response schemas (`backend/models.py`)

- `CheckRequest.use_llm` default: `True` → `False`
- `CheckRequest.llm_provider` default: `"anthropic"` → `None`
- `CheckHistoryItem.llm_provider` / `llm_model`: annotated "legacy DB field, audit-only"
- Two `Form()` blocks in `main.py` (one for `/api/check`, one for batch URL handler): defaults flipped to `None` / `False` so the OpenAPI schema stops advertising LLM as the default behaviour

### Layer 5 — frontend (`web-ui/`)

- `InputSection.jsx` no longer sends `llm_provider`, `llm_model`, `use_llm`, `api_key`, `hallucination_*` fields in the POST body
- `useCheckStore.js` request constructor matches the same purge
- `referenceStatus.js` removes the `unverified && !isCheckComplete → 'checking'` branch, so refs immediately render ❓ when sources can't decide (no more waiting for a phantom hallucination phase)
- `OnboardingBanner.jsx`, `SettingsPanel.jsx`, `StatusSection.jsx`, `LoginPage.jsx`: all LLM-related copy removed or qualified

### Layer 6 — internal modules

- `src/refchecker/core/hallucination_policy.py` `run_hallucination_check()` hard-codes `llm_client = None`, `web_searcher = None` at function entry. Docstring updated to reflect that the function is now a database-only existence check; LLM params retained as no-op kwargs for upstream merge compatibility.
- `src/refchecker/core/identity_resolver.py` is the canonical verification primitive. The free function `is_acceptable_candidate` now delegates to a module-level default `IdentityResolver` instance so both entry points share observability hooks and test injection (`set_default_resolver` / `using_resolver`).

---

## What replaces the LLM in each role

| Upstream LLM role | This fork's replacement |
|-------|--------|
| LLM picks which candidate from search results is "the right paper" | `IdentityResolver`: DOI/arXiv-ID short-circuit accept, then four hard-reject rules (title floor / first-author mismatch / containment / short-title evidence) |
| LLM searches the web when database returns nothing | Multi-source parallel fan-out with `as_completed()` + cancellation: SS, CrossRef, OpenAlex, DBLP, ACL Anthology, arXiv, OpenReview, GitHub, experimental CN-filter. First acceptable result wins; ❓ if all reject |
| LLM re-verifies fields when database match is suspicious | Field-level diff is **downgraded to info** (year off by 1 between arXiv preprint and venue publication is expected; not a hallucination signal) |
| LLM provides natural-language explanations | `Decision.reasons` list inside `IdentityResolver` — concrete reasons like `accept: DOI exact match` or `reject (rule 2): first author "Goodfellow" != "Bengio" and 0 author overlap`. Not yet surfaced in UI (planned). |

---

## Tradeoffs we accept

1. **Chinese papers**: experimental support only. We filter OpenAlex + CrossRef for Chinese-language entries. We do **NOT** integrate with CNKI / 万方 / 维普 / AMiner because they require institutional licensing and a Chinese corporate entity. Honest UI label: "中文论文实验性支持（基于 OpenAlex + CrossRef 中文过滤；未接入 CNKI / 万方 / 维普 / AMiner）".

2. **Subtle field-level errors**: a citation that says "Year 2018, Venue NIPS" when the real paper is "Year 2017, Venue ICLR" will be marked **verified** if title + first-author match. Upstream's LLM step would flag this as suspicious; we don't. Our judgement: the field discrepancy is more often database noise than user error.

3. **Genuinely fabricated references that closely mimic a real paper**: if AI generated a citation with the title and first author of a real paper but invented an arxiv ID and venue, we accept it as verified. We rely on IdentityResolver Rule 2 (first-author mismatch) and Rule 4 (short title needs supporting evidence) to catch the obvious forgeries; cleverer ones can slip through. Future work: add a second pass that checks DOI/arxiv-ID validity, not just match.

4. **Performance**: removing the LLM step actually makes verification *faster*, not slower. P0-B's `as_completed` + cancellation means a strong-ID match returns in ~50-200ms even when slow sources are still in flight. See `docs/perf-baseline.md` if it exists.

---

## How to re-enable LLM if you fork downstream

If you're forking this fork for a use case where LLM verification is appropriate, here's the minimum invasive set of changes:

1. **wrapper.py**: change `if False:` back to the upstream condition (`if h_provider or cache_dir:`). The construction code is preserved verbatim.
2. **main.py**: delete the chokepoint sanitisation block at the top of `run_check()`. Restore the `Form()` defaults from `None`/`False` to upstream values if you want OpenAPI to advertise LLM availability.
3. **/api/llm-configs/***: revert each `raise HTTPException(410, ...)` to the original body. Bodies for `validate_llm_config` and `list_llm_models` are still present below the raise as comments.
4. **tests/contract/**: update or delete the contract tests that lock in no-LLM behaviour. **Don't silently weaken them** — change the assertions to match the new contract you want to enforce.
5. **frontend/**: re-add the LLM fields to the request body in `InputSection.jsx` and the request constructor in `useCheckStore.js`. Re-add the LLM selector UI components that were deleted from `SettingsPanel.jsx`.
6. **docs/**: update or remove the fork notice in `README.md` and `docs/README.md`. Update `AGENTS.md` to remove the no-LLM hard contract section.

The cost is real but bounded — there's no architectural lock-in beyond the explicit contract tests. The dead code preserved for merge safety means most of upstream's LLM behaviour can be turned back on by editing ~5 files.

---

## Inventory of inert code

For the exhaustive list of LLM code paths that remain in the repo but never execute:

- [`docs/dead-code-audit-wrapper.md`](dead-code-audit-wrapper.md) — Codex-generated audit of `backend/refchecker_wrapper.py` (47 entries grouped by reachability tier)

For the contract that enforces no-LLM at runtime:

- `tests/contract/test_no_llm_contract.py` — Codex-authored runtime + AST checks
- `tests/contract/test_no_llm_callsites.py` — AST guard against `run_check()` regression
- `tests/contract/test_no_llm_endpoints.py` — AST guard against `/api/llm-configs/*` revival

For the concurrency contract these changes enabled:

- `tests/concurrency/test_thread_safety.py` — per-thread `_api_failed` isolation, `as_completed` cancellation, thread-local sessions

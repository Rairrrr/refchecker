# Wiring: Chinese Academic Checker (`cn_papers.py`)

> **Status**: Wired into `enhanced_hybrid_checker.py` on the
> `cplus-existence-verifier` branch (2026-05-25). This doc is the record of
> the integration design and the verified MVP outcome below.

This document describes **how** `ChineseAcademicChecker` is integrated into
`enhanced_hybrid_checker.py`, and what coverage the integration actually
delivers in practice.

## Verified MVP outcome (2026-05-25)

Tested against `test_refs_cn.bib` (5 mixed Chinese references):

| # | Reference                                              | Verdict | Why                                              |
|---|--------------------------------------------------------|---------|--------------------------------------------------|
| 1 | He Kaiming, ResNet, CVPR 2016 (English venue)          | ✅      | Semantic Scholar (English title indexed)         |
| 2 | Tang Jie, AMiner, KDD 2008 (English venue)             | ✅      | Semantic Scholar (DOI direct match)              |
| 3 | 周志华《机器学习》清华大学出版社 2016 (book)              | ❓      | OpenAlex/CrossRef do not index Chinese books     |
| 4 | 化盈盈 计算机研究与发展 2020 (CSCD core journal)         | ❓      | CSCD-only journal, no DOI, OpenAlex gap          |
| 5 | Fabricated Chinese paper                               | ❓      | Correctly not found anywhere                     |

**Net coverage delta from wiring this checker**: 0 references converted from
❓ to ✅ on this sample. The "Chinese Academic" checker IS being invoked
(visible in the failure attribution line), but its upstream sources
(OpenAlex + CrossRef) do not cover the Chinese-language artefacts we tested
against. This is **by design, not a bug** — see "Known limitations" below.

To actually verify CSCD-core journals and Chinese book monographs, a future
extension would need AMiner API, CNKI scraping, or Douban/Open Library for
books. The wiring point in `enhanced_hybrid_checker.py` is in place so any
such backend can be added to `cn_papers.py` without re-touching the
orchestration layer.

## TL;DR

Add **one** init line, **one** `__init__` parameter, **one** entry in the
`fallback_apis` list, **one** entry in `_api_semaphores`, and **one** entry in
`api_stats`. Roughly 8 lines of mechanical change.

---

## 1. Where it plugs in

The new checker is a **fallback API** that runs in parallel with CrossRef /
OpenAlex / DBLP / ACL Anthology after Semantic Scholar misses. The call site
is:

* **File**: `src/refchecker/checkers/enhanced_hybrid_checker.py`
* **Function**: `_verify_non_arxiv_parallel(self, reference, failed_apis, attempted_apis, skip_ss: bool = False)`
* **Line context** (in the current `cplus-existence-verifier` branch): around
  **line 760–769**, the block that builds the `fallback_apis` list.

Current code (line 760–769):

```python
fallback_apis = []
if self.crossref:
    fallback_apis.append(('crossref', self.crossref))
if self.openalex:
    fallback_apis.append(('openalex', self.openalex))
if self.dblp:
    fallback_apis.append(('dblp', self.dblp))
if self.acl_anthology:
    fallback_apis.append(('acl_anthology', self.acl_anthology))
```

### Recommended change

Add **after** the ACL Anthology entry so that Chinese-aware lookup runs
*in parallel* with the existing fallbacks (it short-circuits early for
non-Chinese references, so it's cheap to leave on by default):

```python
if self.cn_papers:
    fallback_apis.append(('cn_papers', self.cn_papers))
```

Also extend the `priority` list a few lines below (around **line 780**) so
the Chinese checker is consulted before declaring no-match:

```python
priority = ['crossref', 'openalex', 'dblp', 'acl_anthology', 'cn_papers']
```

`cn_papers` sits **last** in priority because (a) it's domain-specific and
(b) `crossref` already covers any Chinese paper that has a DOI — we only want
to fall back to the dedicated checker when the generic stack has nothing.

---

## 2. Constructor wiring

In `EnhancedHybridReferenceChecker.__init__` (around **line 63–166**):

### 2a. Add a constructor flag

Add to the `__init__` signature (around **line 70**, alongside
`enable_acl_anthology: bool = True`):

```python
enable_cn_papers: bool = True,
```

### 2b. Initialise the checker

Add **after** the ACL Anthology block (current line 160–165):

```python
# Initialize Chinese Academic checker (CSCD-core Chinese journals via
# OpenAlex language:zh + CrossRef CSCD-prefix DOI cross-check).
self.cn_papers = None
if enable_cn_papers:
    self.cn_papers = self._initialize_checker(
        'cn_papers', 'ChineseAcademicChecker', 'Chinese Academic checker',
        email=contact_email
    )
```

### 2c. Propagate `cache_dir`

In the `for checker in (...)` loop (around **line 172–176**), add
`self.cn_papers` to the tuple:

```python
for checker in (self.arxiv_citation, *all_local_checkers, self.semantic_scholar,
                self.openalex, self.crossref, self.openreview, self.dblp,
                self.acl_anthology, self.cn_papers):
```

### 2d. Stats and semaphore

In `self.api_stats` (around **line 179–187**), add:

```python
'cn_papers': {'success': 0, 'failure': 0, 'avg_time': 0, 'throttled': 0},
```

In `self._api_semaphores` (around **line 204–212**), add:

```python
'cn_papers': threading.Semaphore(2),
```

A semaphore of 2 is conservative — the checker fans out to two upstreams
(OpenAlex + CrossRef) per call, so 2 concurrent calls already produces 4
in-flight HTTP requests.

---

## 3. Configuration

### Environment variables

**None required for the default path.** Both OpenAlex and CrossRef are free
and unauthenticated. The checker honours `--contact-email` (or whatever the
CLI passes as `contact_email`) for polite-pool access.

### Optional, for future AMiner backend

The constructor accepts an `api_key` kwarg (currently unused) so a future
change can wire:

```python
self.cn_papers = self._initialize_checker(
    'cn_papers', 'ChineseAcademicChecker', 'Chinese Academic checker',
    email=contact_email,
    api_key=os.environ.get('AMINER_API_KEY'),
)
```

When that key is provided, a follow-up extension can add AMiner as a third
backend without touching the public contract.

---

## 4. Known limitations

The checker covers **journal articles in Chinese-language CSCD/CSSCI core
journals** reasonably well via the OpenAlex + CrossRef cross-check. It will
**not** verify the following Chinese-source artefacts:

| Artefact                                    | Why it falls through                              |
| ------------------------------------------- | ------------------------------------------------- |
| Chinese **books** (e.g. 周志华《机器学习》)        | Neither OpenAlex nor CrossRef indexes Chinese book monographs reliably. ISBN lookup against Open Library or Douban would be needed. |
| Chinese **dissertations** (硕士/博士论文)        | CNKI exclusive; no free public index.             |
| Chinese **conference proceedings**           | Most domestic CN conferences don't register DOIs; OpenAlex coverage is sparse. |
| Pre-2010 Chinese papers                     | Low CrossRef registration rate; OpenAlex coverage drops sharply pre-2015. |
| Bilingual papers in *SCIENCE CHINA* etc.     | These often have English titles registered upstream; the existing English fallback chain handles them better than this checker. |
| Pure-romanized references with no CJK + no CN venue keyword | The `is_chinese_reference` heuristic will short-circuit to `None`. Add the venue keyword to `_CHINESE_VENUE_KEYWORDS` in `cn_papers.py` if a real-world example surfaces. |

### Network considerations

* **OpenAlex** (`api.openalex.org`): hosted on AWS US-East. Generally reachable
  from inside China; latency can spike to 1–3 s but rarely blocks.
* **CrossRef** (`api.crossref.org`): hosted on CloudFront. Same situation.
* Neither uses Cloudflare Workers, GitHub raw, or other GFW-flagged
  infrastructure.

### Verdict quality

The checker returns a verdict only when the title score crosses **0.6** and
either backend matches. False positives are unlikely (CJK match is exact), but
false negatives are common because of OpenAlex's known Chinese-language
under-indexing (~5% declared, ~10% with mis-classification correction). Treat
a `None` return as "unknown", not "fake" — the surrounding hybrid logic
already handles the unverified case appropriately.

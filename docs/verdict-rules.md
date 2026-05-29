# 判定规则 / Verdict Rules

> Single source of truth for "how does a reference end up as
> verified / suggestion / warning / error?". The Python module
> `src/refchecker/core/verdict_rules.py` carries the authoritative
> docstring; this file is the human-facing companion (Chinese first,
> English follows).

## 1. 四个结果状态 / Four result statuses

每条参考文献核查完成后，会落到 **6 种终态**中的一种。其中 4 种是"结果"
判定（按严重程度排序），另外 2 种是平行通道：

| 状态 | 严重度 | 触发条件 |
|------|------|---------|
| **error** | 最高 | 任一字段错误属于 *身份级不匹配* (identity mismatch)：标题、第一作者、ArXiv ID、DOI 等指向了"另一篇论文"。 |
| **warning** | 中 | 无错误。匹配上了论文，但某字段被 checker 标记为可疑（如 arXiv 版本变更）。 |
| **suggestion** | 低 | 无错误、无警告。核心标识匹配，仅 *字段差异*（year / venue / author / doi）通过 `downgrade_field_diffs_to_info` 降级为建议。 |
| **verified** | 无 | 无任何问题；或 *unverified* 状态因引用 URL 被网页检查器确认而升级。 |
| **unverified** | — | 所有学术数据源（Semantic Scholar / arXiv / CrossRef / OpenAlex / OpenReview）均未返回匹配条目，且引用 URL 也无法证实。 |
| **hallucination** | — | LLM 通道判定 `verdict='LIKELY'`。此 fork 默认硬关闭 LLM，所以仅作为外部 payload 通道存在；前端若发现 LLM 元数据反而能匹配引用，会回滚为 verified。 |

四个"结果"状态形成 **严格阶梯**：只有当所有更严重的状态都没触发时，才会落
到下一级。例如：有 1 项 error + 3 项 suggestion → status = error；没有
error + 1 项 warning + 5 项 suggestion → status = warning。

---

## 2. 字段差异如何升降级 / Field diff demotion table

`downgrade_field_diffs_to_info`（见 `src/refchecker/utils/error_utils.py`）
是关键转化器。当 checker 已经匹配上论文（有 `verified_data`）时，下列字段的
差异从 error/warning **降级为 suggestion**：

| 字段 | 降级前默认 | 降级后 | 备注 |
|------|---------|------|------|
| `year` | error | suggestion | 若 ArXiv 预印本存在且 \|cited−db\| ≤ 1，直接丢弃（预印年 vs 发表年的天然歧义）。 |
| `venue` | error | suggestion | 同一论文在不同库可能记为期刊或会议。 |
| `author` | error | suggestion | 作者数差异、长作者列表的"等"处理差异都属此类。 |
| `doi` | error | suggestion | 跨库 DOI 记录差异。 |

下列字段 **永不降级**（即使 checker 匹配上了论文，差异也保留为 error）：

| 信号 | 原因 |
|------|------|
| `title` 不匹配 | 标题决定论文身份。 |
| `Author 1 mismatch` / `first author mismatch` | 第一作者通常是论文唯一身份点。 |
| `no matching authors` | 一个匹配作者都没有 → 极可能是另一篇论文。 |
| `unverified` 且无 URL 确认 | 啥都没找到。 |
| `incorrect arxiv id ... points to different paper` | ArXiv ID 指向了另一篇论文。 |

> **例外 — `source_title_corruption`**：当论文身份被独立确认（≥80% 一对一作者覆盖
> + 年份匹配）但来源库返回**损坏的标题**（全大写截断片段，如 Semantic Scholar 把
> ReAct 论文的标题存成 `"LANGUAGE MODELS"`）时，标题差异不报 `error_type:title`，
> 而是以 `info_type:'source_title_corruption'` 直接作为 **suggestion** 发出——
> 引用是对的，损坏的是数据库记录。判别见
> `text_utils.is_source_title_corruption`（5 条 AND：found 是 cited 真子串、非前缀、
> 全大写≥2词、年份差≤1、≥80% 一对一作者覆盖）。真正错误/伪造的标题仍保留为 error。
> 已知残留：后缀/中间位置的全大写**真**标题超串攻击尚未覆盖，待"第二来源完整标题确认"补强。

---

## 3. unverified 和 verified 之间的特殊路径 / Verified-via-URL upgrade

当所有学术数据源都未返回匹配时，引用 URL 进入"网页检查器"通路：

1. 如果 URL 是 PDF/HTML 且页面正文包含论文标题 → 升级为 **verified**，
   `matched_database = "Web page"`，理由："通过引用 URL 直接确认论文存在
   （其他数据库未匹配）"。
2. 如果 URL 不是学术域名 + 不是直接 PDF 且唯一错误是 'url' 类型 → 该 'url'
   错误被剥离，但仍然 **unverified**。
3. 其它情况 → 保持 **unverified**。

---

## 4. 不管什么状态都给理由 / Every verdict carries a reason

每条参考文献在后端 payload 中带 `verdict_reason`（zh-CN）和
`verdict_reason_en`（en-US）字段，由 `compute_verdict_reason()` 生成。前端
ReferenceCard 在状态徽章下方渲染该理由。即使是 `verified` 也会显示，例如：

- `verified`：「标题、作者、年份与 Semantic Scholar 数据一致。」
- `verified (via URL)`：「通过引用 URL 直接确认论文存在（其他数据库未匹配）。」
- `suggestion (1 field)`：「核心标识匹配，年份 字段与数据库存在差异 — 已降级为建议（已在 Semantic Scholar 匹配论文）。」
- `warning (1 item)`：「1 项警告（年份）：minor year drift」
- `error (multiple)`：「3 项错误，首条（ArXiv ID）：points to different paper`」
- `unverified`：「未在 Semantic Scholar 等已查询数据源中找到匹配条目。」
- `hallucination`：「判定为疑似伪造引用：Cited authors don't match any real publication...」

---

## 5. 与代码对应关系 / Code location index

| 概念 | 文件 |
|------|------|
| 主分类逻辑 | `backend/refchecker_wrapper.py:_format_verification_result` |
| 字段降级 | `src/refchecker/utils/error_utils.py:downgrade_field_diffs_to_info` |
| 文档化规则 + reason 生成 | `src/refchecker/core/verdict_rules.py` |
| 规则单测 | `tests/unit/test_verdict_rules.py` |
| 前端 status 派生 | `web-ui/src/utils/referenceStatus.js:getEffectiveReferenceStatus` |
| 前端 reason 兜底 | `web-ui/src/utils/verdictReason.js` *(阶段 3 新增)* |
| 前端 reason 渲染 | `web-ui/src/components/ReferenceCard/ReferenceCard.jsx` |
| Hallucination 判定（预过滤） | `src/refchecker/core/hallucination_policy.py:pre_screen_hallucination` |

---

## 6. English summary

A reference exits verification with exactly one of these statuses (four
"result" tiers in strict severity order, plus two orthogonal channels):

| Status | Triggered when |
|--------|----------------|
| **error** | Any entry is an identity-level mismatch (title, first-author, wrong-ArXiv-ID, wrong-DOI, no matching authors). |
| **warning** | No errors. A checker flagged a field with `warning_type` (e.g. arXiv version-update notes). |
| **suggestion** | No errors, no warnings. Only field diffs in `{year, venue, author, doi}` were demoted via `downgrade_field_diffs_to_info` because identity already matched. |
| **verified** | No issues, or an `unverified` was upgraded after the webpage checker confirmed the cited URL really contains the paper. |
| **unverified** | No academic database matched and the URL pathway could not confirm either. |
| **hallucination** | External LLM channel verdict `LIKELY`. LLM is hard-disabled in this fork, so this is only reachable via cached payloads or forks that re-enable it. |

Every reference carries `verdict_reason` (zh-CN) and `verdict_reason_en`
(en-US) in the API payload so the UI can show *why* the status was
assigned, not just *what* the status is. The reason text is generated by
`compute_verdict_reason()` in `src/refchecker/core/verdict_rules.py`.

The four severity tiers are strict: a reference with 1 error + 3
suggestions is `error`; with 0 errors + 1 warning + 5 suggestions it is
`warning`; with 0 errors + 0 warnings + N suggestions it is
`suggestion`. There is no per-field weighting beyond what's encoded in
the downgrade table.

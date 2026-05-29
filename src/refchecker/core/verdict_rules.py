"""Reference verification verdict rules — single source of truth.

This module is the **canonical, documented** explanation of how this fork
decides whether a citation comes back as ``verified`` / ``suggestion`` /
``warning`` / ``error`` (the four "result" statuses the user sees), plus
the two adjacent statuses ``unverified`` (couldn't reach a source of
truth) and ``hallucination`` (LLM-disabled here, but the channel exists
for forks that re-enable it).

The classification itself runs inside
``backend.refchecker_wrapper._format_verification_result`` — this module
does NOT re-classify. It only computes a one-sentence human-readable
``verdict_reason`` so the frontend can render the rule that fired.

────────────────────────  Classification rules  ────────────────────────

The rules below are derived from (and pinned by) the unit tests in
``tests/unit/test_verdict_rules.py``. Keep this docstring and that test
file in sync. If you change the rule, you change both.

A reference enters the formatter with a raw error list and exits with
exactly one of these statuses:

    ┌─────────────┬─────────────────────────────────────────────────────┐
    │ Status      │ Triggered when …                                    │
    ├─────────────┼─────────────────────────────────────────────────────┤
    │ error       │ Any sanitised entry has ``error_type`` ∉            │
    │             │ {unverified, suggestion, warning} AND is not the    │
    │             │ "URL references paper" special case.                │
    │             │ Identity-level mismatches always land here:         │
    │             │ title, first-author, no-matching-authors,           │
    │             │ wrong-ArXiv-ID, wrong-DOI, fabricated reference.    │
    ├─────────────┼─────────────────────────────────────────────────────┤
    │ warning     │ No errors. At least one entry carries the original  │
    │             │ ``warning_type`` (set by checkers when the paper    │
    │             │ matches but a field is suspect, e.g. arXiv version  │
    │             │ update notes).                                      │
    ├─────────────┼─────────────────────────────────────────────────────┤
    │ suggestion  │ No errors, no warnings. At least one entry carries  │
    │             │ ``info_type`` — typically a field diff demoted by   │
    │             │ ``downgrade_field_diffs_to_info`` (year, venue,     │
    │             │ author, doi) once identity is confirmed.            │
    ├─────────────┼─────────────────────────────────────────────────────┤
    │ unverified  │ Any entry has ``error_type='unverified'`` AND no    │
    │             │ real error/warning/suggestion AND the cited URL was │
    │             │ NOT confirmed by the webpage checker.               │
    ├─────────────┼─────────────────────────────────────────────────────┤
    │ verified    │ No issues, OR ``unverified`` was upgraded because   │
    │             │ the webpage checker confirmed the cited URL really  │
    │             │ contains the cited paper title.                     │
    ├─────────────┼─────────────────────────────────────────────────────┤
    │ hallucination│ Externally stamped via                             │
    │             │ ``hallucination_assessment.verdict='LIKELY'``.      │
    │             │ Frontend may override back to ``verified`` when     │
    │             │ LLM-found metadata matches citation                 │
    │             │ (see referenceStatus.js).                           │
    └─────────────┴─────────────────────────────────────────────────────┘

The four "result" statuses (verified / suggestion / warning / error) form
a strict severity ladder: each is only chosen when none of the strictly
more severe statuses fired. ``unverified`` and ``hallucination`` are
orthogonal (separate channels), but rendered alongside the four results.

────────────────────────  Field-diff taxonomy  ────────────────────────

Fields that can be **downgraded** from error to suggestion (because
they're metadata variations across databases, not citation errors):

    year, venue, author, doi

Fields that **stay as errors** (because they signal a wrong paper match):

    title, first-author mismatch, no-matching-authors,
    unverified-with-no-URL-confirmation,
    wrong-ArXiv-ID, wrong-DOI

Exception — ``source_title_corruption``: a title diff is demoted to an
``info_type`` suggestion (NOT a title error) when the matched paper's identity
is independently confirmed (strong author overlap + matching year) but the
source database served a malformed/truncated title — e.g. Semantic Scholar
storing the ReAct paper title as "LANGUAGE MODELS". The substring + non-prefix +
all-caps + author + year gate in ``text_utils.is_source_title_corruption`` keeps
a genuinely wrong or fabricated title a hard error, so ``title`` itself remains
an identity error type.

Special case — year on arXiv preprints: when the cited year and DB year
differ by ≤ 1 AND the paper has an arXiv preprint, the year note is
dropped entirely (preprint year vs publication year is legitimate
ambiguity, e.g. LoRA: arXiv 2021, ICLR 2022).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


__all__ = [
    "DOWNGRADABLE_FIELD_TYPES",
    "IDENTITY_ERROR_TYPES",
    "compute_verdict_reason",
]


# Fields that can be demoted to ``suggestion`` once paper identity is
# confirmed. Mirrors ``downgradable_field_types`` in
# refchecker.utils.error_utils.downgrade_field_diffs_to_info.
DOWNGRADABLE_FIELD_TYPES = frozenset({"year", "venue", "author", "doi"})

# Error types that ALWAYS keep error severity — they signal the matched
# paper is the wrong paper (identity-level mismatch).
IDENTITY_ERROR_TYPES = frozenset({"title", "arxiv_id", "doi_conflict"})


# ────────────────  Field-type translations (zh / en)  ────────────────

_FIELD_ZH = {
    "title": "标题",
    "author": "作者",
    "authors": "作者",
    "year": "年份",
    "venue": "期刊/会议",
    "journal": "期刊",
    "booktitle": "会议",
    "doi": "DOI",
    "arxiv_id": "ArXiv ID",
    "url": "URL",
    "unverified": "未验证",
    "multiple": "多项问题",
    "check_failed": "核查失败",
    "unknown": "未知问题",
    "info": "提示信息",
    "timeout": "超时",
    # arXiv self-attestation downgrade — see enhanced_hybrid_checker.
    # _apply_single_source_downgrade. arXiv has no peer-review gate, so
    # a paper that only verifies via arXiv (and isn't yet indexed by
    # Semantic Scholar) could equally well be a real preprint or a
    # fabricated reference whose author uploaded a matching arXiv entry.
    "single_source_arxiv": "仅 arXiv 自陈",
    # Source database served a malformed/truncated title for a paper whose
    # identity is otherwise confirmed (author + year). See
    # text_utils.is_source_title_corruption.
    "source_title_corruption": "来源库标题损坏",
}

_FIELD_EN = {
    "title": "title",
    "author": "authors",
    "authors": "authors",
    "year": "year",
    "venue": "venue",
    "journal": "journal",
    "booktitle": "booktitle",
    "doi": "DOI",
    "arxiv_id": "ArXiv ID",
    "url": "URL",
    "unverified": "unverified",
    "multiple": "multiple issues",
    "check_failed": "check failed",
    "unknown": "unknown issue",
    "info": "info",
    "timeout": "timeout",
    "single_source_arxiv": "arXiv self-attestation only",
    "source_title_corruption": "corrupted source title",
}


def _field_zh(field: str) -> str:
    return _FIELD_ZH.get(field, field)


def _field_en(field: str) -> str:
    return _FIELD_EN.get(field, field)


def _short(text: Any, limit: int = 80) -> str:
    s = str(text or "").strip().replace("\n", " ")
    if len(s) <= limit:
        return s
    return s[: limit - 1].rstrip() + "…"


def _matched_db_label(reference: Dict[str, Any]) -> str:
    raw = reference.get("matched_database") or ""
    if isinstance(raw, str) and raw.strip():
        normalized = raw.strip()
        # The wrapper stamps ``matched_database='Web page'`` for the
        # cited-URL-confirmation pathway (see _format_verification_result).
        # Translate to the user-facing concept so _reason_verified can
        # route through its dedicated branch.
        if normalized.lower() in ("web page", "webpage", "网页", "cited url", "cited_url"):
            return "引用 URL"
        return normalized
    # Fall back to inspecting authoritative URLs.
    for entry in reference.get("authoritative_urls") or []:
        url_type = (entry.get("type") or "").lower()
        if url_type == "semantic_scholar":
            return "Semantic Scholar"
        if url_type == "openalex":
            return "OpenAlex"
        if url_type == "arxiv":
            return "arXiv"
        if url_type == "doi":
            return "CrossRef / DOI"
        if url_type == "openreview":
            return "OpenReview"
        if url_type == "verified_url":
            return "引用 URL"
    return ""


# ─────────────────────────  Reason builders  ─────────────────────────


def _reason_verified(reference: Dict[str, Any]) -> Tuple[str, str]:
    db = _matched_db_label(reference)
    if db == "引用 URL":
        return (
            "通过引用 URL 直接确认论文存在（其他数据库未匹配）。",
            "Confirmed via the cited URL (no academic database matched).",
        )
    if db:
        return (
            f"标题、作者、年份与 {db} 数据一致。",
            f"Title, authors, year match the entry in {db}.",
        )
    return (
        "未发现需要报告的差异。",
        "No discrepancies to report.",
    )


def _suggestion_field_summary(suggestions: List[Dict[str, Any]]) -> Tuple[str, str]:
    """Summarise downgraded field diffs for the suggestion reason."""
    fields_zh: List[str] = []
    fields_en: List[str] = []
    seen: set = set()
    for s in suggestions:
        field = (s.get("suggestion_type") or s.get("info_type") or "").lower()
        if not field or field in seen:
            continue
        seen.add(field)
        fields_zh.append(_field_zh(field))
        fields_en.append(_field_en(field))
    if not fields_zh:
        return "", ""
    if len(fields_zh) == 1:
        return fields_zh[0], fields_en[0]
    return "、".join(fields_zh), ", ".join(fields_en)


def _reason_suggestion(reference: Dict[str, Any]) -> Tuple[str, str]:
    suggestions = reference.get("suggestions") or []
    n = len(suggestions)
    fields_zh, fields_en = _suggestion_field_summary(suggestions)
    db = _matched_db_label(reference)
    db_zh = f"（已在 {db} 匹配论文）" if db else ""
    db_en = f" (paper matched in {db})" if db else ""
    if fields_zh:
        return (
            f"核心标识匹配，{fields_zh} 字段与数据库存在差异 — 已降级为建议{db_zh}。",
            (
                f"Identity matches; {fields_en} field(s) differ from the database "
                f"— demoted to suggestion{db_en}."
            ),
        )
    return (
        f"{n} 条改进建议，未影响核心标识匹配{db_zh}。",
        f"{n} suggestion(s); core identity unchanged{db_en}.",
    )


def _reason_warning(reference: Dict[str, Any]) -> Tuple[str, str]:
    warnings = reference.get("warnings") or []
    n = len(warnings)
    first = warnings[0] if warnings else {}
    detail = _short(first.get("error_details") or first.get("warning_details") or "", 60)
    field = (first.get("error_type") or first.get("warning_type") or "").lower()
    field_zh = _field_zh(field) if field else ""
    field_en = _field_en(field) if field else ""
    suffix_zh = f"：{detail}" if detail else ""
    suffix_en = f": {detail}" if detail else ""
    if n == 1:
        head_zh = f"1 项警告" + (f"（{field_zh}）" if field_zh else "")
        head_en = "1 warning" + (f" ({field_en})" if field_en else "")
        return (
            f"{head_zh}{suffix_zh}",
            f"{head_en}{suffix_en}",
        )
    return (
        f"{n} 项警告，首条" + (f"（{field_zh}）" if field_zh else "") + f"{suffix_zh}",
        f"{n} warnings; first" + (f" ({field_en})" if field_en else "") + f"{suffix_en}",
    )


def _reason_error(reference: Dict[str, Any]) -> Tuple[str, str]:
    errors = [
        e for e in (reference.get("errors") or [])
        if (e.get("error_type") or "").lower() != "unverified"
    ]
    n = len(errors)
    if n == 0:
        # Defensive: status=='error' with empty errors list shouldn't
        # happen, but produce a sane reason if it does.
        return ("发现错误（详情缺失）。", "Error reported but details missing.")
    first = errors[0]
    field = (first.get("error_type") or "").lower()
    field_zh = _field_zh(field) if field else ""
    field_en = _field_en(field) if field else ""
    detail = _short(first.get("error_details") or "", 80)
    suffix_zh = f"：{detail}" if detail else ""
    suffix_en = f": {detail}" if detail else ""
    if n == 1:
        head_zh = f"1 项错误" + (f"（{field_zh}）" if field_zh else "")
        head_en = "1 error" + (f" ({field_en})" if field_en else "")
    else:
        head_zh = f"{n} 项错误，首条" + (f"（{field_zh}）" if field_zh else "")
        head_en = f"{n} errors; first" + (f" ({field_en})" if field_en else "")
    return (f"{head_zh}{suffix_zh}", f"{head_en}{suffix_en}")


def _reason_unverified(reference: Dict[str, Any]) -> Tuple[str, str]:
    db = _matched_db_label(reference)
    if db:
        return (
            f"未在 {db} 等已查询数据源中找到匹配条目。",
            f"No matching entry found in {db} or other queried sources.",
        )
    return (
        "查询过的学术数据源未返回匹配条目（Semantic Scholar、arXiv、CrossRef 等）。",
        "No queried academic source returned a matching entry "
        "(Semantic Scholar, arXiv, CrossRef, etc.).",
    )


def _reason_hallucination(reference: Dict[str, Any]) -> Tuple[str, str]:
    assessment = reference.get("hallucination_assessment") or {}
    explanation = _short(assessment.get("explanation") or "", 100)
    if explanation:
        return (
            f"判定为疑似伪造引用：{explanation}",
            f"Flagged as likely hallucinated: {explanation}",
        )
    return (
        "判定为疑似伪造引用（核心字段无法在任何来源被验证）。",
        "Flagged as likely hallucinated (core fields not verifiable in any source).",
    )


# ────────────────────────  Public entry point  ────────────────────────


def compute_verdict_reason(reference: Dict[str, Any]) -> Tuple[str, str]:
    """Return ``(reason_zh, reason_en)`` for an already-classified reference.

    The reference dict is expected to have the shape produced by
    ``_format_verification_result`` (or ``_format_error_result``):
    ``status``, ``errors``, ``warnings``, ``suggestions``, optionally
    ``matched_database``, ``authoritative_urls``, ``hallucination_assessment``.

    This function does not look at ``_raw_errors``; if you need raw
    classification, that lives in ``_format_verification_result``.

    The function is pure (no I/O), idempotent, and safe to call on any
    payload — defensive defaults ensure a sane reason for every input.
    """
    status = (reference.get("status") or "").strip().lower()

    if status == "hallucination":
        return _reason_hallucination(reference)
    if status == "error":
        return _reason_error(reference)
    if status == "warning":
        return _reason_warning(reference)
    if status == "suggestion":
        return _reason_suggestion(reference)
    if status == "unverified":
        return _reason_unverified(reference)
    if status == "verified":
        return _reason_verified(reference)
    # Transient or unknown status — keep the slot present but conservative.
    return ("等待核查结果。", "Awaiting verification result.")

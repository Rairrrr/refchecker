"""Regression tests for silent-failure audit fixes F-06 + F-07 in the
WebUI wrapper.

These don't share a fixture file because each fix is independent and the
wrapper's full construction is heavy (lots of optional checker init).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture(scope="module")
def wrapper_class():
    import backend.refchecker_wrapper as module
    return module.ProgressRefChecker


# ─────────────── F-07: _format_error_result schema parity ───────────────


def test_format_error_result_includes_hallucination_assessment_key(wrapper_class):
    """The error-path result dict must carry every key that the success-path
    dict does, so downstream consumers can index without defending against
    schema divergence."""
    instance = wrapper_class.__new__(wrapper_class)  # skip __init__
    ref = {"title": "X", "authors": ["Y"], "year": 2020}
    result = instance._format_error_result(ref, 0, RuntimeError("boom"))
    assert "hallucination_assessment" in result, (
        "F-07 regression: _format_error_result must include "
        "hallucination_assessment key (set to None) to match the "
        "success-path schema in _format_verification_result"
    )
    assert result["hallucination_assessment"] is None


def test_format_error_result_keeps_existing_keys(wrapper_class):
    """Belt-and-suspenders: confirm the existing schema isn't broken."""
    instance = wrapper_class.__new__(wrapper_class)
    ref = {"title": "X"}
    result = instance._format_error_result(ref, 7, ValueError("nope"))
    for key in (
        "index", "title", "authors", "year", "venue", "cited_url",
        "status", "errors", "warnings", "suggestions", "authoritative_urls",
        "corrected_reference",
    ):
        assert key in result, f"existing key {key!r} disappeared"
    assert result["status"] == "error"
    assert result["index"] == 7


# ─────────────── F-06: BibTeX parse failure emits progress event ──────


@pytest.mark.asyncio
async def test_bibtex_parse_failure_emits_progress_event(wrapper_class):
    """When BibTeX extraction blows up, the user must see a progress event
    saying so — silent PDF fallback hides parser regressions."""
    instance = wrapper_class.__new__(wrapper_class)
    instance.progress_callback = AsyncMock()
    instance.cancel_event = None

    # Patch the inner extraction function to raise; the inner path also
    # imports things lazily, so patch at the module's import site.
    with patch(
        "backend.refchecker_wrapper.extract_latex_references",
        side_effect=RuntimeError("synthetic parser regression"),
    ):
        refs, source_type = await instance._extract_references_from_bibtex(
            "@article{x, title={Y}}"
        )

    assert refs == [], "fallback contract preserved"
    assert source_type is None, "fallback contract preserved"

    # emit_progress should have been called with an "extracting" event
    # whose message mentions BibTeX failure.
    calls = instance.progress_callback.await_args_list
    assert calls, (
        "F-06 regression: BibTeX parse failure must emit a progress event "
        "so the frontend (and tests) can see the silent fallback"
    )
    seen_bibtex_fail = False
    for call in calls:
        args = call.args or ()
        kwargs = call.kwargs or {}
        event = args[0] if args else kwargs.get("event_type")
        data = args[1] if len(args) > 1 else kwargs.get("data") or {}
        if event == "extracting" and "BibTeX" in (data.get("message") or ""):
            seen_bibtex_fail = True
            break
    assert seen_bibtex_fail, (
        "expected an 'extracting' progress event whose message mentions "
        "BibTeX failure; got " + repr(calls)
    )


@pytest.mark.asyncio
async def test_bibtex_parse_failure_does_not_crash_when_progress_callback_missing(
    wrapper_class,
):
    """The progress emission must not become a new silent-failure
    pathway itself — if no callback is wired, the function should still
    return the documented ([], None) tuple cleanly."""
    instance = wrapper_class.__new__(wrapper_class)
    instance.progress_callback = None  # no callback installed
    instance.cancel_event = None

    with patch(
        "backend.refchecker_wrapper.extract_latex_references",
        side_effect=RuntimeError("synthetic parser regression"),
    ):
        refs, source_type = await instance._extract_references_from_bibtex(
            "@article{x, title={Y}}"
        )

    assert refs == []
    assert source_type is None

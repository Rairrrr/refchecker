"""AST contract: every ``run_check(...)`` callsite in backend/main.py must
pass deterministic-only args (None for LLM provider/model/key/endpoint and
False for use_llm). Catches future regressions where a new endpoint
re-introduces LLM bypass — historically the recheck and batch paths did
this and shipped silently because the existing /api/check contract test
didn't cover them.

This complements ``test_no_llm_contract.py``:
- That file proves the wrapper + /api/check endpoint honour the contract.
- This file proves every CALLER of run_check honours the contract too.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest


MAIN_PY = Path(__file__).parents[2] / "backend" / "main.py"

# Positional argument layout of backend.main.run_check (after self/cls
# convention does not apply because it's a free function):
#   0: session_id          5: llm_model
#   1: check_id            6: api_key
#   2: paper_source        7: endpoint
#   3: source_type         8: use_llm
#   4: llm_provider        9: cancel_event
#                         10: user_id (optional)
LLM_POSITIONAL_NONE_INDICES = (4, 5, 6, 7)  # llm_provider, llm_model, api_key, endpoint
USE_LLM_POSITIONAL_INDEX = 8

# Keyword args we also check when present.
NONE_KEYWORDS = (
    "llm_provider",
    "llm_model",
    "api_key",
    "endpoint",
    "hallucination_provider",
    "hallucination_model",
    "hallucination_api_key",
    "hallucination_endpoint",
)


def _is_constant(node: ast.expr | None, value) -> bool:
    """True iff ``node`` is an ``ast.Constant`` whose value equals ``value``.

    Uses ``is`` comparison so ``None is None`` and ``False is False`` are
    distinguished correctly from numeric 0 / empty string.
    """
    return isinstance(node, ast.Constant) and node.value is value


def _collect_run_check_calls(tree: ast.AST) -> list[ast.Call]:
    """Return every ``run_check(...)`` ast.Call node anywhere in the module.

    Includes calls nested inside ``asyncio.create_task(run_check(...))``
    and awaited calls.
    """
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "run_check"
    ]


@pytest.fixture(scope="module")
def main_module_tree() -> ast.AST:
    source = MAIN_PY.read_text(encoding="utf-8")
    return ast.parse(source)


def test_at_least_one_run_check_callsite_exists(main_module_tree):
    """Smoke check — if this fails the import path / parse is broken,
    not the contract."""
    calls = _collect_run_check_calls(main_module_tree)
    assert calls, "expected at least one run_check(...) callsite in main.py"


def test_all_run_check_callsites_pass_none_for_llm_positionals(main_module_tree):
    """Positional llm_provider/llm_model/api_key/endpoint must be the
    literal ``None``. Variable references (e.g. ``llm_provider``) fail
    this check — that's the regression we're guarding against."""
    failures = []
    for call in _collect_run_check_calls(main_module_tree):
        for idx in LLM_POSITIONAL_NONE_INDICES:
            if idx >= len(call.args):
                continue  # not provided positionally; covered by NONE_KEYWORDS
            if not _is_constant(call.args[idx], None):
                failures.append(
                    f"line {call.lineno}: positional arg #{idx} is not literal None"
                )
    assert not failures, "\n".join(failures)


def test_all_run_check_callsites_pass_false_for_use_llm(main_module_tree):
    """Positional use_llm must be the literal ``False``."""
    failures = []
    for call in _collect_run_check_calls(main_module_tree):
        if USE_LLM_POSITIONAL_INDEX >= len(call.args):
            continue
        if not _is_constant(call.args[USE_LLM_POSITIONAL_INDEX], False):
            failures.append(
                f"line {call.lineno}: positional use_llm is not literal False"
            )
    assert not failures, "\n".join(failures)


def test_all_run_check_callsites_pass_none_for_llm_keywords(main_module_tree):
    """Keyword args matching LLM-related names must be literal ``None``."""
    failures = []
    for call in _collect_run_check_calls(main_module_tree):
        for kw in call.keywords:
            if kw.arg in NONE_KEYWORDS:
                if not _is_constant(kw.value, None):
                    failures.append(
                        f"line {call.lineno}: keyword {kw.arg!r} is not literal None"
                    )
    assert not failures, "\n".join(failures)

"""AST contract: every ``/api/llm-configs/*`` route in backend/main.py
must respond with HTTP 410 Gone (retired endpoint). The function bodies
historically managed LLM provider configs, validated keys against
OpenAI/Anthropic/Google, and listed live model catalogues — all of which
contradict the no-LLM fork's stance.

This test walks the AST instead of starting the FastAPI app + a TestClient
because auth + DB mocking for 7 endpoints would dwarf the actual check.
The complementary runtime check lives in ``test_no_llm_contract.py``
where it can share Codex's existing fixtures.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Iterator

import pytest


MAIN_PY = Path(__file__).parents[2] / "backend" / "main.py"

# Decorator URL patterns we expect to be retired.
RETIRED_PATH_PREFIX = "/api/llm-configs"


def _decorator_route_path(decorator: ast.expr) -> str | None:
    """Return the path string from `@app.<method>("/path")` decorators."""
    if not isinstance(decorator, ast.Call):
        return None
    func = decorator.func
    if not isinstance(func, ast.Attribute):
        return None
    if not isinstance(func.value, ast.Name) or func.value.id != "app":
        return None
    if func.attr not in {"get", "post", "put", "delete", "patch"}:
        return None
    if not decorator.args:
        return None
    first = decorator.args[0]
    if isinstance(first, ast.Constant) and isinstance(first.value, str):
        return first.value
    return None


def _iter_retired_endpoint_functions(
    tree: ast.AST,
) -> Iterator[tuple[str, ast.AsyncFunctionDef | ast.FunctionDef]]:
    """Yield ``(route_path, func_def)`` for every retired-LLM endpoint."""
    for node in ast.walk(tree):
        if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
            continue
        for decorator in node.decorator_list:
            path = _decorator_route_path(decorator)
            if path and path.startswith(RETIRED_PATH_PREFIX):
                yield path, node
                break


def _first_executable_statement(
    func: ast.AsyncFunctionDef | ast.FunctionDef,
) -> ast.stmt | None:
    """Skip the docstring (if any) and return the first real statement."""
    for stmt in func.body:
        if (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, str)
        ):
            continue
        return stmt
    return None


def _is_410_raise(stmt: ast.stmt) -> bool:
    """True iff stmt is ``raise HTTPException(status_code=410, ...)``."""
    if not isinstance(stmt, ast.Raise) or stmt.exc is None:
        return False
    call = stmt.exc
    if not isinstance(call, ast.Call):
        return False
    name = call.func.id if isinstance(call.func, ast.Name) else None
    if name != "HTTPException":
        return False
    for kw in call.keywords:
        if kw.arg == "status_code":
            if isinstance(kw.value, ast.Constant) and kw.value.value == 410:
                return True
    return False


@pytest.fixture(scope="module")
def main_module_tree() -> ast.AST:
    return ast.parse(MAIN_PY.read_text(encoding="utf-8"))


def test_retired_endpoint_set_has_all_7_routes(main_module_tree):
    """Smoke: if this drops below 7 someone deleted endpoints (also bad —
    upstream merge expects them present)."""
    routes = sorted({path for path, _ in _iter_retired_endpoint_functions(main_module_tree)})
    expected = {
        "/api/llm-configs",
        "/api/llm-configs/{config_id}",
        "/api/llm-configs/{config_id}/set-default",
        "/api/llm-configs/validate",
        "/api/llm-configs/models",
    }
    # `/api/llm-configs` covers GET+POST, `/api/llm-configs/{config_id}` covers PUT+DELETE.
    # 5 unique paths total across 7 (method, path) pairs.
    assert set(routes) == expected, f"unexpected route set: {routes}"


def test_every_retired_endpoint_raises_410_first(main_module_tree):
    """Each LLM-configs handler's first executable statement must be
    ``raise HTTPException(status_code=410, ...)``. Comments and the
    docstring are skipped. Catches any future re-implementation that
    sneaks live LLM logic back in."""
    failures = []
    for path, func in _iter_retired_endpoint_functions(main_module_tree):
        first = _first_executable_statement(func)
        if first is None or not _is_410_raise(first):
            failures.append(
                f"{path} ({func.name}): first statement is not "
                f"`raise HTTPException(status_code=410, ...)`"
            )
    assert not failures, "\n".join(failures)


def test_cache_dir_description_does_not_mention_llm(main_module_tree):
    """The /api/settings cache_dir description used to advertise caching
    of "LLM responses" — a no-LLM tool should not. Keeps the public
    settings catalogue honest."""
    for node in ast.walk(main_module_tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        text = node.value
        if "Directory for caching" in text and "LLM" in text:
            pytest.fail(
                f"Found a cache description string still mentioning LLM:\n  {text!r}"
            )


def test_check_request_defaults_are_no_llm():
    """backend.models.CheckRequest must default to no-LLM. Even though
    the active /api/check endpoint uses Form() and ignores this model,
    the OpenAPI schema is consumed by clients (incl. our test fixtures)
    and must not advertise LLM as default behaviour."""
    from backend.models import CheckRequest
    fields = CheckRequest.model_fields
    assert fields["use_llm"].default is False, "use_llm must default to False"
    assert fields["llm_provider"].default is None, "llm_provider must default to None"
    assert fields["llm_model"].default is None, "llm_model must default to None"

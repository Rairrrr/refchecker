import ast
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def wrapper_module():
    import backend.refchecker_wrapper as module

    return module


@pytest.fixture
def api_module(monkeypatch):
    import backend.main as module

    module.active_checks.clear()
    yield module
    module.active_checks.clear()
    module.app.dependency_overrides.clear()


def test_wrapper_never_constructs_llm_verifier(wrapper_module):
    provider = MagicMock()
    provider.is_available.return_value = False
    scratch = Path("refchecker_contract_tests")

    with (
        patch("refchecker.llm.hallucination_verifier.LLMHallucinationVerifier") as verifier_cls,
        patch.object(wrapper_module, "EnhancedHybridReferenceChecker"),
        patch.object(wrapper_module, "create_llm_provider", return_value=provider),
        patch.object(wrapper_module.Path, "mkdir", return_value=None),
    ):
        checker = wrapper_module.ProgressRefChecker(
            llm_provider="openai",
            llm_model="gpt-4o",
            api_key="sk-fake",
            endpoint="https://llm.invalid",
            use_llm=True,
            cache_dir=str(scratch / "cache"),
            hallucination_provider="openai",
            hallucination_model="gpt-4o",
            hallucination_api_key="sk-fake-2",
            hallucination_endpoint="https://hallucination.invalid",
            semantic_scholar_api_key="ss-fake",
            db_path=str(scratch / "papers.db"),
            db_paths={"s2": str(scratch / "papers.db")},
        )

    verifier_cls.assert_not_called()
    assert checker.hallucination_verifier is None


def test_wrapper_source_contains_if_false_guard():
    source_path = Path(__file__).parents[2] / "backend" / "refchecker_wrapper.py"
    tree = ast.parse(source_path.read_text(encoding="utf-8"))

    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            child.parent = parent

    def call_name(func):
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            return func.attr
        return None

    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and call_name(node.func) == "LLMHallucinationVerifier"
    ]

    for call in calls:
        ancestor = getattr(call, "parent", None)
        guarded = False
        while ancestor is not None:
            guarded = (
                isinstance(ancestor, ast.If)
                and isinstance(ancestor.test, ast.Constant)
                and ancestor.test.value is False
            )
            if guarded:
                break
            ancestor = getattr(ancestor, "parent", None)
        assert guarded


def test_api_check_ignores_deprecated_llm_fields(monkeypatch, api_module):
    captured_kwargs = {}

    class StubDB:
        async def get_setting(self, _name):
            return None

        async def create_pending_check(self, **_kwargs):
            return 42

    class DummyTask:
        def cancel(self):
            return None

    async def fake_user():
        return api_module.UserInfo(id=0, name="Local User", provider="local", is_admin=True)

    def fake_run_check(
        session_id,
        check_id,
        paper_source,
        source_type,
        llm_provider,
        llm_model,
        api_key,
        endpoint,
        use_llm,
        cancel_event,
        user_id=0,
        semantic_scholar_api_key=None,
        hallucination_provider=None,
        hallucination_model=None,
        hallucination_api_key=None,
        hallucination_endpoint=None,
    ):
        api_module.ProgressRefChecker(
            llm_provider=llm_provider,
            llm_model=llm_model,
            api_key=api_key,
            endpoint=endpoint,
            use_llm=use_llm,
            progress_callback=None,
            cancel_event=cancel_event,
            check_id=check_id,
            title_update_callback=None,
            bibliography_source_callback=None,
            semantic_scholar_api_key=semantic_scholar_api_key,
            db_path=None,
            db_paths=None,
            cache_dir=None,
            hallucination_provider=hallucination_provider,
            hallucination_model=hallucination_model,
            hallucination_api_key=hallucination_api_key,
            hallucination_endpoint=hallucination_endpoint,
        )

        async def noop():
            return None

        return noop()

    def capture_init(self, *args, **kwargs):
        captured_kwargs.update(kwargs)
        self.hallucination_verifier = None
        return None

    def fake_create_task(coro):
        coro.close()
        return DummyTask()

    monkeypatch.setattr(api_module, "db", StubDB())
    monkeypatch.setattr(api_module, "_acquire_user_check_slot", AsyncMock(return_value=True))
    monkeypatch.setattr(api_module, "_log_usage_event_safe", AsyncMock())
    monkeypatch.setattr(api_module, "run_check", fake_run_check)
    monkeypatch.setattr(api_module.asyncio, "create_task", fake_create_task)
    api_module.app.dependency_overrides[api_module.require_user] = fake_user

    with patch.object(api_module.ProgressRefChecker, "__init__", capture_init):
        response = TestClient(api_module.app).post(
            "/api/check",
            data={
                "source_type": "text",
                "source_text": "@article{x, title={Y}, author={Z}}",
                "text": "@article{x, title={Y}, author={Z}}",
                "llm_provider": "openai",
                "use_llm": "true",
                "api_key": "sk-leaked",
                "hallucination_provider": "openai",
                "hallucination_api_key": "sk-leaked-2",
            },
        )

    assert response.status_code == 200
    assert {
        "use_llm": captured_kwargs.get("use_llm"),
        "llm_provider": captured_kwargs.get("llm_provider"),
        "api_key": captured_kwargs.get("api_key"),
        "hallucination_provider": captured_kwargs.get("hallucination_provider"),
        "hallucination_api_key": captured_kwargs.get("hallucination_api_key"),
    } == {
        "use_llm": False,
        "llm_provider": None,
        "api_key": None,
        "hallucination_provider": None,
        "hallucination_api_key": None,
    }


def _calls_under_if_false_ancestor(source_path: Path, target_names: set[str]) -> list[ast.Call]:
    """Return the AST Call nodes whose function name is in ``target_names``
    AND that are NOT enclosed by an ``if False:`` ancestor.

    Used to enforce that LLM-constructing call sites in the no-LLM fork are
    *hard*-gated by ``if False:`` blocks, not soft-gated by runtime-dependent
    booleans like ``if not llm_disabled:``.

    A returned non-empty list is a violation.
    """
    tree = ast.parse(source_path.read_text(encoding="utf-8"))

    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            child.parent = parent

    def call_name(func: ast.AST) -> str | None:
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            return func.attr
        return None

    violations: list[ast.Call] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if call_name(node.func) not in target_names:
            continue

        ancestor = getattr(node, "parent", None)
        guarded = False
        while ancestor is not None:
            if (
                isinstance(ancestor, ast.If)
                and isinstance(ancestor.test, ast.Constant)
                and ancestor.test.value is False
            ):
                guarded = True
                break
            ancestor = getattr(ancestor, "parent", None)
        if not guarded:
            violations.append(node)
    return violations


def test_refchecker_core_llm_construction_is_hard_gated():
    """``core/refchecker.py`` must not soft-gate its LLM construction sites.

    The two historical sites are:
      * ``LLMHallucinationVerifier(...)`` in ``ArxivReferenceChecker.__init__``
      * ``create_llm_provider(...)`` + ``ReferenceExtractor(...)`` inside
        ``_initialize_llm_extractor``

    Both must sit inside ``if False:`` blocks so the no-LLM contract is
    enforced at code-shape level — no runtime config can re-enable them
    without a literal source edit.
    """
    source_path = (
        Path(__file__).parents[2]
        / "src"
        / "refchecker"
        / "core"
        / "refchecker.py"
    )

    violations = _calls_under_if_false_ancestor(
        source_path,
        target_names={
            "LLMHallucinationVerifier",
            "create_llm_provider",
            "ReferenceExtractor",
        },
    )

    assert not violations, (
        "core/refchecker.py has LLM-constructing call sites that are NOT "
        f"under ``if False:`` blocks (lines: "
        f"{[v.lineno for v in violations]}). The no-LLM fork relies on a "
        "static/structural guard; soft gates like ``if not llm_disabled:`` "
        "are insufficient because they trust caller cooperation."
    )


def test_validate_llm_connection_helper_is_removed():
    """``_validate_llm_connection_or_raise`` was an orphaned fork-introduced
    helper that made live test calls against LLM providers before persisting
    credentials. It must stay deleted now that ``/api/llm-configs/validate``
    returns 410 — keeping the helper around invites future callers to
    reintroduce a server-side LLM proxy path.
    """
    source_path = Path(__file__).parents[2] / "backend" / "main.py"
    source = source_path.read_text(encoding="utf-8")
    assert "def _validate_llm_connection_or_raise" not in source, (
        "_validate_llm_connection_or_raise should be deleted; its only "
        "caller (/api/llm-configs/validate) is now a 410 stub. If you have "
        "a legitimate reason to bring it back, also update this test."
    )


def test_run_hallucination_check_overrides_llm_clients():
    from refchecker.core import hallucination_policy

    llm_client = MagicMock()
    web_searcher = MagicMock()

    with (
        patch.object(hallucination_policy, "pre_screen_hallucination", return_value=("needs_llm", None)),
        patch.object(hallucination_policy, "assess_hallucination") as assess,
    ):
        assess.side_effect = lambda _entry, llm_client=None, web_searcher=None: llm_client.deep_check(
            web_searcher=web_searcher
        )
        result = hallucination_policy.run_hallucination_check(
            {"ref_title": "Y", "error_type": "title"},
            llm_client=llm_client,
            web_searcher=web_searcher,
        )

    assert result is None
    assert llm_client.mock_calls == []
    assert web_searcher.mock_calls == []

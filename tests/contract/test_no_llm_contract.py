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

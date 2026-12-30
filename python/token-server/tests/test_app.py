from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.genai import types

from ariontalk_token_server.app import create_token_app


@pytest.fixture(autouse=True)
def default_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-api-key")
    monkeypatch.delenv("GEMINI_LIVE_MODEL", raising=False)
    monkeypatch.delenv("CORS_ORIGIN", raising=False)


def make_test_client(
    *,
    cors_origin: str | list[str] | None = None,
    raise_error: Exception | None = None,
) -> tuple[TestClient, dict[str, Any]]:
    state: dict[str, Any] = {
        "config": None,
        "api_key": None,
        "factory_calls": 0,
        "closed": False,
    }

    async def mock_create(*, config: types.CreateAuthTokenConfig) -> Any:
        state["config"] = config
        if raise_error is not None:
            raise raise_error
        return SimpleNamespace(name="auth_tokens/mock-token-123")

    async def mock_aclose() -> None:
        state["closed"] = True

    def factory(api_key: str) -> Any:
        state["api_key"] = api_key
        state["factory_calls"] += 1
        auth_tokens = SimpleNamespace(create=mock_create)
        aio = SimpleNamespace(auth_tokens=auth_tokens, aclose=mock_aclose)
        return SimpleNamespace(aio=aio)

    app = create_token_app(cors_origin=cors_origin, create_client=factory)
    return TestClient(app), state


def test_defaults_to_gemini_4_live_reuses_client_and_closes_on_lifespan_exit() -> None:
    test_client, state = make_test_client()
    with test_client as client:
        res1 = client.post("/api/token", json={})
        res2 = client.post("/api/token", json={})

        assert res1.status_code == 200
        assert res2.status_code == 200
        assert res1.json() == {
            "token": "auth_tokens/mock-token-123",
            "model": "gemini-4-live",
        }
        assert state["api_key"] == "test-api-key"
        assert state["factory_calls"] == 1
        assert state["closed"] is False

    assert state["closed"] is True

    token_cfg: types.CreateAuthTokenConfig = state["config"]
    assert isinstance(token_cfg, types.CreateAuthTokenConfig)
    assert token_cfg.uses == 1

    constraints = token_cfg.live_connect_constraints
    assert constraints is not None
    assert constraints.model == "gemini-4-live"

    live_cfg = constraints.config
    assert live_cfg is not None
    dumped = live_cfg.model_dump(exclude_none=True)
    assert live_cfg.thinking_config is None
    assert "thinking_config" not in dumped
    assert live_cfg.tools is None
    assert "tools" not in dumped
    assert live_cfg.system_instruction is None
    assert "system_instruction" not in dumped


def test_respects_gemini_live_model_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_LIVE_MODEL", "gemini-custom-env-live")
    test_client, state = make_test_client()
    with test_client as client:
        res = client.post("/api/token", json={})

    assert res.status_code == 200
    assert res.json() == {
        "token": "auth_tokens/mock-token-123",
        "model": "gemini-custom-env-live",
    }
    assert state["config"].live_connect_constraints.model == "gemini-custom-env-live"


def test_allows_request_body_model_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_LIVE_MODEL", "gemini-custom-env-live")
    test_client, state = make_test_client()
    with test_client as client:
        res = client.post("/api/token", json={"model": "gemini-req-override-live"})

    assert res.status_code == 200
    assert res.json() == {
        "token": "auth_tokens/mock-token-123",
        "model": "gemini-req-override-live",
    }
    assert state["config"].live_connect_constraints.model == "gemini-req-override-live"


def test_declares_highlight_and_scroll_with_blocking_behavior() -> None:
    test_client, state = make_test_client()
    with test_client as client:
        res = client.post("/api/token", json={"interactiveHighlights": True})

    assert res.status_code == 200
    tools = state["config"].live_connect_constraints.config.tools
    assert isinstance(tools, list)
    assert len(tools) == 1
    assert tools[0].function_declarations is not None
    decl = tools[0].function_declarations[0]
    assert decl.name == "highlight_and_scroll"
    assert decl.behavior == types.Behavior.BLOCKING


def test_builds_system_instruction_with_language_and_page_context() -> None:
    test_client, state = make_test_client()
    with test_client as client:
        res = client.post(
            "/api/token",
            json={
                "lang": "es",
                "voice": "Zephyr",
                "pageTitle": "Guía lunar",
                "pageUrl": "https://example.com/luna",
                "pageContent": "[sec-1] Introducción\nCómo fotografiar la luna.",
                "interactiveHighlights": True,
            },
        )

    assert res.status_code == 200
    live_cfg = state["config"].live_connect_constraints.config
    voice_cfg = live_cfg.speech_config.voice_config.prebuilt_voice_config
    assert voice_cfg.voice_name == "Zephyr"

    prompt = str(live_cfg.system_instruction)
    assert "Respond in Spanish." in prompt
    assert "highlight_and_scroll" in prompt
    assert "PAGE TITLE: Guía lunar" in prompt
    assert "PAGE URL: https://example.com/luna" in prompt
    assert "[sec-1] Introducción" in prompt


def test_supports_auto_language_and_ignores_extra_fields_and_empty_body() -> None:
    test_client, state = make_test_client()
    with test_client as client:
        empty_res = client.post("/api/token")
        assert empty_res.status_code == 200

        res = client.post(
            "/api/token",
            json={
                "lang": "auto",
                "pageContent": "Hello world",
                "greetingLang": "es",
                "customExtraField": {"nested": True},
            },
        )

    assert res.status_code == 200
    prompt = str(state["config"].live_connect_constraints.config.system_instruction)
    assert "Respond in the same language the user speaks." in prompt


def test_error_responses_use_token_manager_error_and_message_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    client_no_key, _ = make_test_client()
    with client_no_key as client:
        res_no_key = client.post("/api/token", json={})
    assert res_no_key.status_code == 500
    assert res_no_key.json() == {
        "error": "Server configuration error",
        "message": "Connection error. Please try again.",
    }

    monkeypatch.setenv("GEMINI_API_KEY", "test-api-key")
    client_fail, state_fail = make_test_client(raise_error=RuntimeError("upstream failure"))
    with client_fail as client:
        res_fail = client.post("/api/token", json={})
        assert res_fail.status_code == 500
        assert res_fail.json() == {
            "error": "Token creation failed",
            "message": "Connection error. Please try again.",
        }

        res_bad_type = client.post("/api/token", json={"interactiveHighlights": ["invalid"]})
        assert res_bad_type.status_code == 422
        body_422 = res_bad_type.json()
        assert "error" in body_422
        assert "message" in body_422

        res_bad_json = client.post(
            "/api/token",
            content="{malformed",
            headers={"Content-Type": "application/json"},
        )
        assert res_bad_json.status_code == 422
        assert "message" in res_bad_json.json()

    assert state_fail["closed"] is True


def test_cors_preflight_default_and_custom_origin() -> None:
    client_default, _ = make_test_client()
    with client_default as client:
        preflight = client.options(
            "/api/token",
            headers={
                "Origin": "https://docs.example.com",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "*"

    client_custom, _ = make_test_client(cors_origin="https://allowed.example.com")
    with client_custom as client:
        allowed = client.options(
            "/api/token",
            headers={
                "Origin": "https://allowed.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        blocked = client.options(
            "/api/token",
            headers={
                "Origin": "https://disallowed.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
    assert allowed.headers.get("access-control-allow-origin") == "https://allowed.example.com"
    assert "access-control-allow-origin" not in blocked.headers


def test_prompt_template_matches_node_token_server() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    ts_prompt = repo_root / "packages" / "token-server" / "src" / "prompts" / "voice-assistant.md"
    py_prompt = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "ariontalk_token_server"
        / "prompts"
        / "voice-assistant.md"
    )
    if ts_prompt.exists():
        assert py_prompt.read_bytes() == ts_prompt.read_bytes()

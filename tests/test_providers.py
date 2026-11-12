import json
from types import SimpleNamespace

import pytest

from plans import fixture_plans
from autoslide.ai import gemini as gemini_mod
from autoslide.ai.base import LLMError
from autoslide.ai.claude import ClaudeLLM
from autoslide.ai.gemini import GeminiLLM
from autoslide.ai.factory import make_llm
from autoslide.model import SlidePlan

PLAN_JSON = fixture_plans()[1].model_dump_json()


class FakeAnthropicMessages:
    def __init__(self, response):
        self.response = response
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.response


def _claude(response):
    msgs = FakeAnthropicMessages(response)
    client = SimpleNamespace(beta=SimpleNamespace(messages=msgs))
    return ClaudeLLM(api_key="x", client=client), msgs


def _resp(text, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)])


def test_claude_builds_request_and_parses():
    llm, msgs = _claude(_resp(PLAN_JSON))
    plan = llm.complete_json("sys", "user", SlidePlan, images=[b"\x89PNG...."])
    assert plan == fixture_plans()[1]
    kw = msgs.kwargs
    assert kw["model"] == "claude-opus-5-5"
    assert kw["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in kw["betas"]
    fmt = kw["output_config"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["schema"]["additionalProperties"] is False
    assert kw["output_config"]["effort"] == "medium"
    content = kw["messages"][0]["content"]
    assert content[0]["type"] == "image" and content[-1]["type"] == "text"


def test_claude_refusal_raises():
    llm, _ = _claude(_resp("", stop="refusal"))
    with pytest.raises(LLMError):
        llm.complete_json("s", "u", SlidePlan)


def test_claude_bad_json_raises():
    llm, _ = _claude(_resp("{not json"))
    with pytest.raises(LLMError):
        llm.complete_json("s", "u", SlidePlan)


class FakeGenaiModels:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return SimpleNamespace(text=out)


def _gemini(outputs, model="gemma-4-31b-it"):
    models = FakeGenaiModels(outputs)
    return GeminiLLM(api_key="x", model=model, client=SimpleNamespace(models=models)), models


def test_gemini_gemma_parses_fenced_json():
    llm, models = _gemini(["Here:\n```json\n" + PLAN_JSON + "\n```"])
    assert llm.complete_json("SYS", "USER", SlidePlan) == fixture_plans()[1]
    call = models.calls[0]
    cfg = call.get("config")
    assert cfg is None or getattr(cfg, "system_instruction", None) is None
    assert "SYS" in json.dumps(call["contents"], default=str)


def test_gemini_model_uses_schema():
    llm, models = _gemini([PLAN_JSON], model="gemini-flash-latest")
    llm.complete_json("SYS", "USER", SlidePlan)
    cfg = models.calls[0]["config"]
    assert cfg.response_mime_type == "application/json"
    assert cfg.system_instruction == "SYS"


def test_gemini_retries_on_429(monkeypatch):
    slept = []
    monkeypatch.setattr(gemini_mod.time, "sleep", lambda s: slept.append(s))
    err = gemini_mod.errors.APIError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    llm, models = _gemini([err, err, PLAN_JSON])
    assert llm.complete_json("s", "u", SlidePlan) == fixture_plans()[1]
    assert slept == [5, 15]


def test_gemini_default_model_from_env(monkeypatch):
    monkeypatch.setenv("AUTOSLIDE_GEMINI_MODEL", "gemma-x")
    llm = GeminiLLM(api_key="x", client=SimpleNamespace(models=None))
    assert llm.model == "gemma-x"


def test_make_llm_missing_key_message_vietnamese(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    for kind in ("gemini", "claude"):
        with pytest.raises(LLMError, match="Chưa có key"):
            make_llm(kind)


def test_make_llm_model_override(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.delenv("AUTOSLIDE_CLAUDE_MODEL", raising=False)
    assert make_llm("gemini", model="gemini-flash-latest").model == "gemini-flash-latest"
    assert make_llm("claude", model="claude-sonnet-5-5").model == "claude-sonnet-5-5"
    assert make_llm("claude").model == "claude-opus-5-5"
    monkeypatch.setenv("AUTOSLIDE_CLAUDE_MODEL", "claude-haiku-4-5")
    assert make_llm("claude").model == "claude-haiku-4-5"


def test_claude_omits_unsupported_params_for_haiku():
    msgs = FakeAnthropicMessages(_resp(PLAN_JSON))
    llm = ClaudeLLM(api_key="x", model="claude-haiku-4-5",
                    client=SimpleNamespace(beta=SimpleNamespace(messages=msgs)))
    llm.complete_json("s", "u", SlidePlan)
    kw = msgs.kwargs
    assert "fallbacks" not in kw and "effort" not in kw["output_config"]
    assert kw["output_config"]["format"]["type"] == "json_schema"

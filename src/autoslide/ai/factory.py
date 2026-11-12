"""Tạo nhà cung cấp AI từ biến môi trường."""
from __future__ import annotations

import os
from typing import Literal

from .base import LLM, LLMError

_KEYS = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY"}


def make_llm(kind: Literal["claude", "gemini"], model: str | None = None) -> LLM:
    env = _KEYS[kind]
    key = os.environ.get(env, "").strip()
    if not key:
        raise LLMError(f"Chưa có key {kind.capitalize()} — đặt biến môi trường {env} (xem README)")
    if kind == "claude":
        from .claude import DEFAULT_MODEL, ClaudeLLM
        return ClaudeLLM(api_key=key, model=model or os.environ.get("AUTOSLIDE_CLAUDE_MODEL") or DEFAULT_MODEL)
    from .gemini import GeminiLLM
    return GeminiLLM(api_key=key, model=model)

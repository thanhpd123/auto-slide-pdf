"""Nhà cung cấp Claude (người dùng tự mang key)."""
from __future__ import annotations

import base64
from typing import Sequence

import anthropic

from .base import LLMError, T
from .schema import parse_json_text, strict_schema


def _media_type(img: bytes) -> str:
    if img[:4] == b"\x89PNG":
        return "image/png"
    if img[:3] == b"GIF":
        return "image/gif"
    if img[:4] == b"RIFF":
        return "image/webp"
    return "image/jpeg"


# Model nhận được fallbacks="default" và output_config.effort
_FALLBACK_MODELS = ("claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5")
DEFAULT_MODEL = "claude-opus-5-5"


class ClaudeLLM:
    name = "claude"
    supports_images = True

    def __init__(self, api_key: str, model: str = DEFAULT_MODEL, effort: str = "medium", client=None):
        self.model = model
        self.effort = effort
        self.client = client or anthropic.Anthropic(api_key=api_key)

    def complete_json(self, system: str, user: str, schema: type[T],
                      images: Sequence[bytes] = ()) -> T:
        content = [{"type": "image", "source": {"type": "base64", "media_type": _media_type(img),
                                                "data": base64.b64encode(img).decode()}}
                   for img in images]
        content.append({"type": "text", "text": user})
        try:
            output_config: dict = {"format": {"type": "json_schema", "schema": strict_schema(schema)}}
            extra: dict = {}
            if self.model in _FALLBACK_MODELS:
                output_config["effort"] = self.effort
                extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
            resp = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": content}],
                output_config=output_config,
                **extra,
            )
        except anthropic.AuthenticationError as e:
            raise LLMError("Key Claude không hợp lệ — kiểm tra lại key") from e
        except anthropic.RateLimitError as e:
            raise LLMError("Claude đang giới hạn tốc độ — thử lại sau ít phút") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude báo lỗi {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("Không kết nối được tới Claude") from e
        if resp.stop_reason == "refusal":
            raise LLMError("Claude từ chối yêu cầu này")
        text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
        return parse_json_text(text, schema)

"""Nhà cung cấp Gemini API (bản miễn phí dùng Gemma)."""
from __future__ import annotations

import json
import os
import time
from typing import Sequence

from google import genai
from google.genai import errors, types

from .base import LLMError, T
from .claude import _media_type
from .schema import parse_json_text, strict_schema

DEFAULT_MODEL = "gemma-4-31b-it"
_BACKOFF = (5, 15, 45)


def _retry_after(e) -> float | None:
    resp = getattr(e, "response", None)
    try:
        return float(resp.headers.get("retry-after")) if resp is not None else None
    except (TypeError, ValueError, AttributeError):
        return None


class GeminiLLM:
    name = "gemini"

    def __init__(self, api_key: str, model: str | None = None, client=None,
                 supports_images: bool | None = None):
        self.model = model or os.environ.get("AUTOSLIDE_GEMINI_MODEL") or DEFAULT_MODEL
        self.client = client or genai.Client(api_key=api_key)
        self.is_gemma = self.model.startswith("gemma")
        # Gemma qua API: chưa xác minh việc nhận ảnh → mặc định tắt kiểm tra ảnh
        self.supports_images = (not self.is_gemma) if supports_images is None else supports_images

    def _request(self, system: str, user: str, schema: type[T], images: Sequence[bytes]):
        parts: list = [types.Part.from_bytes(data=img, mime_type=_media_type(img)) for img in images]
        if self.is_gemma:
            # Gemma không nhận system_instruction / JSON mode: nhét vào nội dung
            prompt = (f"{system}\n\nReturn ONLY one JSON object matching this JSON schema:\n"
                      f"{json.dumps(strict_schema(schema), ensure_ascii=False)}\n\n{user}")
            return dict(model=self.model, contents=parts + [prompt])
        cfg = types.GenerateContentConfig(system_instruction=system,
                                          response_mime_type="application/json",
                                          response_schema=schema)
        return dict(model=self.model, contents=parts + [user], config=cfg)

    def complete_json(self, system: str, user: str, schema: type[T],
                      images: Sequence[bytes] = ()) -> T:
        req = self._request(system, user, schema, images)
        for attempt in range(len(_BACKOFF) + 1):
            try:
                resp = self.client.models.generate_content(**req)
                return parse_json_text(resp.text, schema)
            except errors.APIError as e:
                if e.code == 429 and attempt < len(_BACKOFF):
                    time.sleep(_retry_after(e) or _BACKOFF[attempt])
                    continue
                if e.code in (401, 403):
                    raise LLMError("Key Gemini không hợp lệ — kiểm tra lại key") from e
                if e.code == 429:
                    raise LLMError("Đã hết lượt miễn phí tạm thời — thử lại sau ít phút") from e
                raise LLMError(f"Gemini báo lỗi {e.code}") from e
        raise LLMError("Gemini không trả lời")  # pragma: no cover

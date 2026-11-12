"""AI giả cho test: trả lần lượt các câu trả lời được cho sẵn."""
from __future__ import annotations

from typing import Sequence

from pydantic import BaseModel, ValidationError

from .base import LLMError, T


class FakeLLM:
    name = "fake"

    def __init__(self, responses: list, supports_images: bool = False):
        self.responses = list(responses)
        self.supports_images = supports_images
        self.calls: list[tuple[str, str, type]] = []

    def complete_json(self, system: str, user: str, schema: type[T],
                      images: Sequence[bytes] = ()) -> T:
        self.calls.append((system, user, schema))
        if not self.responses:
            raise LLMError("FakeLLM: hết câu trả lời")
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        if isinstance(r, BaseModel):
            return r
        try:
            return schema.model_validate(r)
        except ValidationError as e:
            raise LLMError(str(e)) from e

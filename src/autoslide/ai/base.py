"""Interface chung cho mọi nhà cung cấp AI."""
from __future__ import annotations

from typing import Protocol, Sequence, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """AI trả lời sai schema, từ chối, hoặc lỗi kết nối."""


class LLM(Protocol):
    name: str
    supports_images: bool

    def complete_json(self, system: str, user: str, schema: type[T],
                      images: Sequence[bytes] = ()) -> T: ...

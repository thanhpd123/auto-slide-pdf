"""Biến schema Pydantic thành JSON schema chặt (mọi trường bắt buộc, không thêm trường)."""
from __future__ import annotations

import json
import re

from pydantic import BaseModel, ValidationError

from .base import LLMError, T


def strict_schema(model: type[BaseModel]) -> dict:
    schema = model.model_json_schema()

    def fix(node):
        if isinstance(node, dict):
            node.pop("default", None)
            node.pop("title", None)
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for k, v in node.items():
                if k in ("properties", "$defs") and isinstance(v, dict):
                    for sub in v.values():  # khoá ở đây là TÊN trường, không phải từ khoá schema
                        fix(sub)
                else:
                    fix(v)
        elif isinstance(node, list):
            for v in node:
                fix(v)

    fix(schema)
    return schema


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_json_text(text: str, schema: type[T]) -> T:
    """Lấy JSON từ câu trả lời (chấp nhận rào ```json) rồi kiểm tra theo schema."""
    m = _FENCE.search(text or "")
    body = m.group(1) if m else (text or "")
    if not m:
        start, end = body.find("{"), body.rfind("}")
        if start != -1 and end > start:
            body = body[start:end + 1]
    try:
        return schema.model_validate(json.loads(body))
    except (json.JSONDecodeError, ValidationError) as e:
        raise LLMError(f"Câu trả lời không đúng định dạng: {str(e)[:300]}") from e

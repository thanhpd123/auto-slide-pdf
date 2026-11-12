"""Lưu kế hoạch bố cục AI đã chọn, để chạy lại cùng slide + template + model thì không phải gọi AI.
Chỉ lưu kế hoạch (mã khối, vai trò, số layout); chữ của slide chỉ dùng để tính mã băm, không được ghi ra."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from .extract import block_text
from .model import LayoutInfo, SlidePlan, SourceSlide

PROMPT_VERSION = "choice-v1"
DEFAULT_DIR = Path.home() / ".autoslide" / "cache"


class PlanCache:
    def __init__(self, root: Path):
        self.root = Path(root)

    @staticmethod
    def key(model: str, slide: SourceSlide, layouts: list[LayoutInfo]) -> str:
        sig = {
            "v": PROMPT_VERSION, "model": model, "no": slide.no,
            "blocks": [[b.id, b.kind, b.left, b.top, b.width, b.height, b.font_pt, block_text(b)]
                       for b in slide.blocks],
            "layouts": [[l.index, l.name, [[p.idx, p.kind, p.left, p.top, p.width, p.height, p.font_pt]
                                           for p in l.placeholders]] for l in layouts],
        }
        return hashlib.sha256(json.dumps(sig, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> SlidePlan | None:
        try:
            return SlidePlan.model_validate_json(self._path(key).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def put(self, key: str, plan: SlidePlan) -> None:
        path = self._path(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(plan.model_dump_json())
            os.replace(tmp, path)
        except OSError:
            pass  # không lưu được cache thì thôi, không làm hỏng lần chạy

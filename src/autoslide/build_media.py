"""Hình học vùng nội dung; chép ảnh, bảng, nhóm hình (Task 7)."""
from __future__ import annotations

from .model import LayoutInfo

EMU_PER_INCH = 914400


def content_area(layout: LayoutInfo, slide_w: int, slide_h: int) -> tuple[int, int, int, int]:
    """Hộp bao các placeholder nội dung; không có thì vùng dưới tiêu đề, lề 0.5 inch."""
    boxes = [p for p in layout.placeholders if p.kind in ("body", "picture", "table", "chart")]
    if boxes:
        l = min(p.left for p in boxes)
        t = min(p.top for p in boxes)
        r = max(p.left + p.width for p in boxes)
        b = max(p.top + p.height for p in boxes)
        return l, t, r - l, b - t
    margin = EMU_PER_INCH // 2
    titles = [p for p in layout.placeholders if p.kind == "title"]
    top = max((p.top + p.height for p in titles), default=margin) + margin // 2
    return margin, top, slide_w - 2 * margin, slide_h - top - margin

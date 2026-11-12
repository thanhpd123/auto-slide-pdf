"""Ước tính chữ có vừa khung không, và chia đoạn thành nhiều trang khi tràn."""
from __future__ import annotations

import re
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from .model import Paragraph, PlaceholderInfo, Run

EMU_PER_PT = 12700
EMU_PER_INCH = 914400
LEVEL_INDENT = int(0.375 * EMU_PER_INCH)
INSET = int(0.2 * EMU_PER_INCH)
_SCALE = 4  # đo ở cỡ chữ ×4 cho chính xác hơn

_FONT_CANDIDATES = [
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf",
]
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")


@lru_cache(maxsize=32)
def _font(size: int):
    for cand in _FONT_CANDIDATES:
        if Path(cand).exists():
            return ImageFont.truetype(cand, size)
    return ImageFont.load_default(size=size)


def _text_width_pt(text: str, font_pt: float) -> float:
    return _font(max(1, round(font_pt * _SCALE))).getlength(text) / _SCALE


def _line_count(text: str, width_pt: float, font_pt: float) -> int:
    if width_pt <= 0:
        return 10**6
    lines, cur = 1, ""
    for word in text.split():
        trial = f"{cur} {word}" if cur else word
        if _text_width_pt(trial, font_pt) <= width_pt:
            cur = trial
            continue
        if cur:
            lines += 1
        # từ quá dài: ngắt theo ký tự
        while _text_width_pt(word, font_pt) > width_pt and len(word) > 1:
            n = max(1, int(len(word) * width_pt / _text_width_pt(word, font_pt)))
            word = word[n:]
            lines += 1
        cur = word
    return lines


def measure_height(paragraphs: list[Paragraph], width_emu: int, font_pt: float) -> int:
    total_pt = 0.0
    for p in paragraphs:
        w_pt = (width_emu - p.level * LEVEL_INDENT) / EMU_PER_PT
        total_pt += _line_count(p.text, w_pt, font_pt) * 1.2 * font_pt + 0.3 * font_pt
    return int(total_pt * EMU_PER_PT)


def fits(paragraphs: list[Paragraph], ph: PlaceholderInfo, safety: float = 0.9) -> bool:
    return measure_height(paragraphs, ph.width - INSET, ph.font_pt) <= ph.height * safety


def _slice_runs(p: Paragraph, start: int, end: int) -> Paragraph:
    out, pos = [], 0
    for r in p.runs:
        a, b = pos, pos + len(r.text)
        pos = b
        lo, hi = max(a, start), min(b, end)
        if lo < hi:
            out.append(replace(r, text=r.text[lo - a:hi - a]))
    return Paragraph(runs=out or [Run("")], level=p.level)


def _sentences(p: Paragraph) -> list[Paragraph]:
    """Tách đoạn theo câu; khoảng trắng giữa câu giữ ở cuối câu trước."""
    text = p.text
    cuts = [m.end() for m in _SENTENCE_END.finditer(text)]
    bounds = [0] + cuts + [len(text)]
    return [_slice_runs(p, a, b) for a, b in zip(bounds, bounds[1:]) if a < b]


def _merge(pieces: list[Paragraph]) -> Paragraph:
    return Paragraph(runs=[r for x in pieces for r in x.runs], level=pieces[0].level)


def _pack(units: list[Paragraph], ph: PlaceholderInfo, merge: bool):
    pages: list[list[Paragraph]] = []
    cur: list[Paragraph] = []
    for u in units:
        trial = [_merge(cur + [u])] if merge else cur + [u]
        if cur and not fits(trial, ph):
            pages.append([_merge(cur)] if merge else cur)
            cur = [u]
        else:
            cur.append(u)
    if cur:
        pages.append([_merge(cur)] if merge else cur)
    return pages


def split_to_fit(paragraphs: list[Paragraph], ph: PlaceholderInfo) -> tuple[list[list[Paragraph]], bool]:
    """Chia thành các trang vừa khung. Trả (trang, còn_tràn)."""
    units: list[Paragraph] = []
    for p in paragraphs:
        if fits([p], ph):
            units.append(p)
            continue
        for chunk in _pack(_sentences(p), ph, merge=True):
            units.extend(chunk)
    pages = _pack(units, ph, merge=False)
    overflow = any(not fits(page, ph) for page in pages)
    return pages, overflow

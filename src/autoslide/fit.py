"""Ước tính chữ có vừa khung không, và chia đoạn thành nhiều trang khi tràn."""
from __future__ import annotations

import re
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from .model import LINE_BREAK, Paragraph, PlaceholderInfo, Run

EMU_PER_PT = 12700
EMU_PER_INCH = 914400
LEVEL_INDENT = int(0.375 * EMU_PER_INCH)
INSET = int(0.2 * EMU_PER_INCH)
_SCALE = 4  # đo ở cỡ chữ ×4 cho chính xác hơn

_FONT_DIRS = [Path("C:/Windows/Fonts"), Path.home() / "AppData/Local/Microsoft/Windows/Fonts",
              Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts",
              Path("/Library/Fonts"), Path("/System/Library/Fonts")]
# font thay thế cùng kích thước chữ (LibreOffice dùng chúng khi máy không có font gốc)
_ALIASES = {"calibri": ["calibri", "carlito"], "cambria": ["cambria", "caladea"],
            "arial": ["arial", "liberationsans", "arimo"], "helvetica": ["liberationsans", "arimo", "arial"],
            "timesnewroman": ["times", "timesnewroman", "liberationserif", "tinos"],
            "couriernew": ["cour", "couriernew", "liberationmono", "cousine"]}
_FALLBACK = ["arial", "liberationsans", "arimo", "dejavusans"]
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")
_CLAUSE_END = re.compile(r"(?<=[,:–—])\s+")


def _norm(name: str) -> str:
    return re.sub(r"[\s_\-]+", "", name.lower()).removesuffix("regular")


@lru_cache(maxsize=1)
def _font_index() -> dict[str, Path]:
    idx: dict[str, Path] = {}
    for d in _FONT_DIRS:
        if d.is_dir():
            for f in d.rglob("*"):
                if f.suffix.lower() in (".ttf", ".otf"):
                    idx.setdefault(_norm(f.stem), f)
    return idx


@lru_cache(maxsize=64)
def find_font_file(name: str | None) -> Path | None:
    idx = _font_index()
    wanted = (_ALIASES.get(_norm(name), [_norm(name)]) if name else []) + _FALLBACK
    for key in wanted:
        if key in idx:
            return idx[key]
    return None


@lru_cache(maxsize=64)
def _font(size: int, name: str | None = None):
    path = find_font_file(name)
    return ImageFont.truetype(str(path), size) if path else ImageFont.load_default(size=size)


def _text_width_pt(text: str, font_pt: float, font_name: str | None = None) -> float:
    return _font(max(1, round(font_pt * _SCALE)), font_name).getlength(text) / _SCALE


def _line_count(text: str, width_pt: float, font_pt: float, font_name: str | None = None) -> int:
    if width_pt <= 0:
        return 10**6
    lines, cur = 1, ""
    for word in text.split():
        trial = f"{cur} {word}" if cur else word
        if _text_width_pt(trial, font_pt, font_name) <= width_pt:
            cur = trial
            continue
        if cur:
            lines += 1
        # từ quá dài: ngắt theo ký tự
        while _text_width_pt(word, font_pt, font_name) > width_pt and len(word) > 1:
            n = max(1, int(len(word) * width_pt / _text_width_pt(word, font_pt, font_name)))
            word = word[n:]
            lines += 1
        cur = word
    return lines


def measure_height(paragraphs: list[Paragraph], width_emu: int, font_pt: float, *,
                   line_spacing: float = 1.0, para_space_pt: float | None = None,
                   font_name: str | None = None) -> int:
    """Chiều cao chữ (EMU). Đã hiệu chỉnh với bản render LibreOffice:
    mỗi dòng 1.2 × cỡ chữ × giãn dòng, mỗi đoạn thêm khoảng cách đoạn của template (mặc định 0.2 × cỡ chữ)."""
    gap = 0.2 * font_pt if para_space_pt is None else para_space_pt
    total_pt = 0.0
    for p in paragraphs:
        w_pt = (width_emu - p.level * LEVEL_INDENT) / EMU_PER_PT
        lines = _line_count(p.text.replace(LINE_BREAK, " "), w_pt, font_pt, font_name) + p.text.count(LINE_BREAK)
        total_pt += lines * 1.2 * font_pt * line_spacing + gap
    return int(total_pt * EMU_PER_PT)


def fits(paragraphs: list[Paragraph], ph: PlaceholderInfo, safety: float = 0.98) -> bool:
    need = measure_height(paragraphs, ph.width - INSET, ph.font_pt, line_spacing=ph.line_spacing,
                          para_space_pt=ph.para_space_pt, font_name=ph.font_name)
    return need + ph.v_inset <= ph.height * safety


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


def _split_line_breaks(p: Paragraph) -> list[Paragraph]:
    """Tách một đoạn tại các xuống dòng mềm (LINE_BREAK) thành nhiều đoạn nhỏ."""
    out: list[Paragraph] = []
    cur: list[Run] = []
    for r in p.runs:
        if r.text == LINE_BREAK:
            if "".join(x.text for x in cur).strip():
                out.append(Paragraph(runs=cur, level=p.level))
            cur = []
        else:
            cur.append(r)
    if "".join(x.text for x in cur).strip():
        out.append(Paragraph(runs=cur, level=p.level))
    return out or [p]


def _split_by_regex(p: Paragraph, pattern: re.Pattern) -> list[Paragraph]:
    text = p.text
    cuts = [m.end() for m in pattern.finditer(text)]
    bounds = [0] + cuts + [len(text)]
    return [_slice_runs(p, a, b) for a, b in zip(bounds, bounds[1:]) if a < b]


def _expand_title_units(paragraphs: list[Paragraph], ph: PlaceholderInfo,
                        pattern: re.Pattern) -> list[tuple[int, Paragraph]]:
    tagged: list[tuple[int, Paragraph]] = []
    for idx, p in enumerate(paragraphs):
        if fits([p], ph):
            tagged.append((idx, p))
            continue
        sub = _split_line_breaks(p) if LINE_BREAK in p.text else [p]
        for u in sub:
            if fits([u], ph):
                tagged.append((idx, u))
            else:
                for chunk in _pack(_split_by_regex(u, pattern), ph, merge=True):
                    for piece in chunk:
                        tagged.append((idx, piece))
    return tagged


def _pack_tagged(tagged: list[tuple[int, Paragraph]], ph: PlaceholderInfo) -> list[list[tuple[int, Paragraph]]]:
    pages: list[list[tuple[int, Paragraph]]] = []
    cur: list[tuple[int, Paragraph]] = []
    for item in tagged:
        trial = [p for _, p in cur] + [item[1]]
        if cur and not fits(trial, ph):
            pages.append(cur)
            cur = [item]
        else:
            cur.append(item)
    if cur:
        pages.append(cur)
    return pages


def split_title_overflow(paragraphs: list[Paragraph], title_ph: PlaceholderInfo) -> tuple[list[Paragraph], list[Paragraph], dict[str, list[str]]]:
    """Đo tràn ô tiêu đề; nếu tràn, giữ phần vừa ô tiêu đề và trả phần thừa để đưa xuống thân bài.
    Trả (giữ_ở_tiêu_đề, phần_thừa, bảng_mảnh_đã_tách_cho_verify)."""
    from .verify import normalize
    if not paragraphs or fits(paragraphs, title_ph):
        return paragraphs, [], {}
    for pat in (_SENTENCE_END, _CLAUSE_END):
        tagged = _expand_title_units(paragraphs, title_ph, pat)
        pages = _pack_tagged(tagged, title_ph)
        if len(pages) >= 2 and fits([p for _, p in pages[0]], title_ph):
            keep = [p for _, p in pages[0]]
            excess = [p for pg in pages[1:] for _, p in pg]
            by_orig: dict[int, list[str]] = {}
            for orig_idx, p in (item for pg in pages for item in pg):
                by_orig.setdefault(orig_idx, []).append(p.text)
            pieces: dict[str, list[str]] = {}
            for orig_idx, orig_p in enumerate(paragraphs):
                emitted = by_orig.get(orig_idx, [])
                if len(emitted) > 1 or (emitted and normalize(emitted[0]) != normalize(orig_p.text)):
                    pieces[normalize(orig_p.text)] = emitted
            return keep, excess, pieces
    # Một câu/đoạn quá dài không thể cắt nhỏ cho vừa ô tiêu đề → chuyển cả xuống thân bài
    return [], list(paragraphs), {}

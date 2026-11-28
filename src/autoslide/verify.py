"""Kiểm chứng chữ: không mất, không thêm, không đổi; và kiểm chứng bản dịch."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from .extract import diagram_texts

_WS = re.compile(r"[\s \u000b]+")
_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def normalize(s: str) -> str:
    return _WS.sub(" ", unicodedata.normalize("NFC", s)).strip()


def _frame_paras(tf) -> list[str]:
    return [p.text if hasattr(p, "text") else "" for p in tf.paragraphs]


def _shape_paras(shape) -> list[str]:
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        return [t for sh in shape.shapes for t in _shape_paras(sh)]
    if getattr(shape, "has_table", False) and shape.has_table:
        return [t for row in shape.table.rows for c in row.cells for t in _frame_paras(c.text_frame)]
    if shape.has_text_frame:
        return _frame_paras(shape.text_frame)
    return diagram_texts(shape)


def deck_paragraphs(path: Path) -> set[str]:
    prs = Presentation(str(path))
    out: set[str] = set()
    for slide in prs.slides:
        texts = [t for sh in slide.shapes for t in _shape_paras(sh)]
        if slide.has_notes_slide:
            texts += _frame_paras(slide.notes_slide.notes_text_frame)
        out |= {normalize(t) for t in texts}
    out.discard("")
    return out


@dataclass
class TextCheck:
    missing: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing and not self.extra


def verify_text(source: Path, output: Path, *, dropped: set[str],
                allowed_suffixes: tuple[str, ...],
                split_pieces: dict[str, list[str]] | None = None,
                joined_pieces: dict[str, list[str]] | None = None,
                allowed_extra: set[str] | None = None,
                expected: set[str] | None = None) -> TextCheck:
    """So chữ file kết quả với file nguồn (hoặc với tập `expected` khi đã dịch)."""
    src = expected if expected is not None else deck_paragraphs(source)
    out = deck_paragraphs(output)
    for suf in allowed_suffixes:
        s = normalize(suf)
        out = {t[: -len(s)].rstrip() if s and t.endswith(s) and t not in src else t for t in out}
    dropped_n = {normalize(d) for d in dropped}
    joined_orig_used: set[str] = set()
    joined_out_used: set[str] = set()
    for joined_raw, parts_raw in (joined_pieces or {}).items():
        jn = normalize(joined_raw)
        parts = [normalize(x) for x in parts_raw if normalize(x)]
        if len(parts) < 2 or not all(p in src for p in parts):
            continue
        if jn != " ".join(parts) and jn != "".join(parts):
            continue
        if jn in out:
            joined_orig_used |= set(parts)
            joined_out_used.add(jn)
        else:
            sp = [normalize(x) for x in (split_pieces or {}).get(jn, []) if normalize(x)]
            if sp and all(x in out for x in sp):
                joined_orig_used |= set(parts)
                joined_out_used |= set(sp)
    pieces_used: set[str] = set()
    missing = []
    for t in sorted(src - out - dropped_n - joined_orig_used):
        pieces = [normalize(x) for x in (split_pieces or {}).get(t, [])]
        pieces = [x for x in pieces if x]
        if pieces and all(x in out for x in pieces):
            pieces_used |= set(pieces)
            continue
        missing.append(t)
    extra = sorted(out - src - pieces_used - joined_out_used - {normalize(x) for x in (allowed_extra or set())})
    return TextCheck(missing=missing, extra=extra)


def expected_paragraphs(source: Path, slides, texts: dict, notes_tr: dict) -> set[str]:
    """Tập đoạn mong đợi sau khi dịch: khối nào đã dịch thì lấy bản dịch, còn lại giữ bản gốc."""
    out: set[str] = set()
    for s in slides:
        for b in s.blocks:
            out |= {normalize(p.text) for p in texts.get(b.id, b.paragraphs)}
        out |= {normalize(p.text) for p in notes_tr.get(s.no, s.notes)}
    out.discard("")
    return out


def _numbers(s: str) -> Counter:
    return Counter(re.sub(r"[.,]", "", m) for m in _NUM.findall(s))


def check_translation(original: str, translated: str, keep_terms: list[str]) -> list[str]:
    problems = []
    if not translated.strip():
        return ["Bản dịch rỗng"]
    lost = _numbers(original) - _numbers(translated)
    if lost:
        problems.append("Thiếu số liệu: " + ", ".join(sorted(lost)))
    for term in keep_terms:
        if term and term in original and term not in translated:
            problems.append(f"Thiếu thuật ngữ giữ nguyên: {term}")
    return problems

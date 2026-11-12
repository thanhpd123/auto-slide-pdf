"""Dịch từng khối chữ, kiểm chứng số liệu/thuật ngữ, ghi file đối chiếu song ngữ."""
from __future__ import annotations

import html
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from pydantic import BaseModel

from .ai.base import LLM, LLMError
from .model import Paragraph, Run, SourceSlide
from .prompts import TRANSLATE_SYSTEM, translate_user
from .verify import check_translation

KEPT_MSG = "Không dịch được an toàn — giữ nguyên chữ gốc"
NOT_TRANSLATED_MSG = "Chữ trong bảng/hình chưa được dịch"


class TranslatedBlock(BaseModel):
    block_id: str
    paragraphs: list[str]


class TranslationBatch(BaseModel):
    blocks: list[TranslatedBlock]


def _common(runs: list[Run], attr: str):
    """Giá trị định dạng chỉ được giữ khi mọi run (có chữ) đều giống nhau."""
    vals = {getattr(r, attr) for r in runs if r.text.strip()}
    return vals.pop() if len(vals) == 1 else None


def _to_paragraphs(original: list[Paragraph], texts: list[str]) -> list[Paragraph]:
    out = []
    for p, t in zip(original, texts):
        fmt = {a: _common(p.runs, a) for a in ("bold", "italic", "underline", "baseline")}
        out.append(Paragraph(runs=[Run(t, **fmt)], level=p.level))
    return out


def _problems(orig: list[Paragraph], got: TranslatedBlock | None, keep_terms: list[str]) -> list[str]:
    if got is None:
        return ["missing block"]
    if len(got.paragraphs) != len(orig):
        return [f"expected {len(orig)} paragraphs, got {len(got.paragraphs)}"]
    errs = []
    for p, t in zip(orig, got.paragraphs):
        errs += check_translation(p.text, t, keep_terms)
    return errs


def _translate_slide(llm: LLM, s: SourceSlide, target_lang: str, keep_terms: list[str],
                     keep_ids: frozenset[str] | set[str] = frozenset()):
    texts: dict[str, list[Paragraph]] = {}
    notes_tr: list[Paragraph] | None = None
    flagged: list[tuple[int, str]] = []
    units: dict[str, list[Paragraph]] = {b.id: b.paragraphs for b in s.blocks
                                         if b.kind == "text" and b.paragraphs and b.id not in keep_ids}
    if s.notes:
        units[f"s{s.no}notes"] = s.notes
    if any(b.kind != "text" and b.paragraphs for b in s.blocks):
        flagged.append((s.no, NOT_TRANSLATED_MSG))
    pending = dict(units)
    errors: dict[str, list[str]] = {}
    for _ in range(2):
        if not pending:
            break
        payload = [{"block_id": k, "paragraphs": [p.text for p in v]} for k, v in pending.items()]
        try:
            batch = llm.complete_json(TRANSLATE_SYSTEM,
                                      translate_user(payload, target_lang, keep_terms, errors),
                                      TranslationBatch)
        except LLMError as e:
            errors = {k: [f"previous attempt failed: {str(e)[:200]}"] for k in pending}
            continue
        got = {b.block_id: b for b in batch.blocks}
        errors = {}
        for k, orig in list(pending.items()):
            errs = _problems(orig, got.get(k), keep_terms)
            if errs:
                errors[k] = errs
                continue
            paras = _to_paragraphs(orig, got[k].paragraphs)
            if k.endswith("notes"):
                notes_tr = paras
            else:
                texts[k] = paras
            del pending[k]
    if pending:
        flagged.append((s.no, KEPT_MSG))
    return texts, notes_tr, flagged


def translate_deck(llm: LLM, slides: list[SourceSlide], target_lang: str, keep_terms: list[str],
                   workers: int = 1, keep_ids: frozenset[str] | set[str] = frozenset()
                   ) -> tuple[dict[str, list[Paragraph]], dict[int, list[Paragraph]], list[tuple[int, str]]]:
    texts: dict[str, list[Paragraph]] = {}
    notes_tr: dict[int, list[Paragraph]] = {}
    flagged: list[tuple[int, str]] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        results = list(ex.map(lambda s: _translate_slide(llm, s, target_lang, keep_terms, keep_ids), slides))
    for s, (t, n, f) in zip(slides, results):
        texts.update(t)
        if n is not None:
            notes_tr[s.no] = n
        flagged += f
    return texts, notes_tr, flagged


def write_bilingual(path: Path, slides: list[SourceSlide], translations: dict[str, list[Paragraph]],
                    notes_tr: dict[int, list[Paragraph]]) -> Path:
    esc = lambda ps: "<br>".join(html.escape(p.text) for p in ps)  # noqa: E731
    rows = []
    for s in slides:
        rows.append(f"<h2>Slide {s.no}</h2><table><tr><th>Gốc</th><th>Bản dịch</th></tr>")
        for b in s.blocks:
            if b.kind == "text" and b.paragraphs:
                tr = translations.get(b.id)
                rows.append(f"<tr><td>{esc(b.paragraphs)}</td>"
                            f"<td>{esc(tr) if tr else '<i>(giữ nguyên)</i>'}</td></tr>")
        if s.notes:
            tr = notes_tr.get(s.no)
            rows.append(f"<tr><td><b>Ghi chú:</b><br>{esc(s.notes)}</td>"
                        f"<td>{esc(tr) if tr else '<i>(giữ nguyên)</i>'}</td></tr>")
        rows.append("</table>")
    doc = ("<!doctype html><html lang='vi'><head><meta charset='utf-8'><title>Đối chiếu bản dịch</title>"
           "<style>body{font-family:sans-serif;max-width:1100px;margin:auto;padding:16px}"
           "table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:6px;"
           "vertical-align:top;width:50%}</style></head><body><h1>Đối chiếu bản dịch</h1>"
           "<p><b>Bản dịch do AI làm, bác sĩ cần đọc lại trước khi trình bày.</b></p>"
           + "".join(rows) + "</body></html>")
    path.write_text(doc, encoding="utf-8")
    return path

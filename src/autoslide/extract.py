"""Đọc slide cũ thành danh sách khối có mã số."""
from __future__ import annotations

from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from .model import Block, Paragraph, Run, SourceSlide


def _run_from(r) -> Run:
    rpr = r._r.rPr
    baseline = None
    if rpr is not None and rpr.get("baseline") is not None:
        baseline = int(rpr.get("baseline"))
    f = r.font
    underline = None if f.underline is None else bool(f.underline)
    return Run(text=r.text, bold=f.bold, italic=f.italic, underline=underline, baseline=baseline)


def _paragraphs(text_frame) -> list[Paragraph]:
    out = []
    for p in text_frame.paragraphs:
        runs = [_run_from(r) for r in p.runs]
        if not "".join(r.text for r in runs).strip():
            continue
        out.append(Paragraph(runs=runs, level=p.level))
    return out


def _max_font(text_frame) -> float | None:
    sizes = [r.font.size.pt for p in text_frame.paragraphs for r in p.runs if r.font.size]
    return max(sizes) if sizes else None


def _group_texts(group) -> tuple[list[Paragraph], float | None]:
    paras: list[Paragraph] = []
    sizes: list[float] = []
    for sh in group.shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            sub, f = _group_texts(sh)
            paras += sub
            if f:
                sizes.append(f)
        elif sh.has_text_frame:
            paras += _paragraphs(sh.text_frame)
            f = _max_font(sh.text_frame)
            if f:
                sizes.append(f)
    return paras, (max(sizes) if sizes else None)


def _table_paragraphs(table) -> list[Paragraph]:
    out = []
    for row in table.rows:
        for cell in row.cells:
            out += _paragraphs(cell.text_frame)
    return out


def _block_from(shape) -> Block | None:
    geom = dict(left=shape.left or 0, top=shape.top or 0,
                width=shape.width or 0, height=shape.height or 0)
    xml = etree.tostring(shape._element)
    st = shape.shape_type
    if st == MSO_SHAPE_TYPE.GROUP:
        paras, f = _group_texts(shape)
        return Block(id="", kind="group", paragraphs=paras, font_pt=f, shape_xml=xml, **geom)
    if st == MSO_SHAPE_TYPE.PICTURE or (shape.is_placeholder and hasattr(shape, "image")):
        try:
            img = shape.image
        except (AttributeError, ValueError):
            img = None
        if img is not None:
            return Block(id="", kind="picture", paragraphs=[], shape_xml=xml,
                         image_blob=img.blob, image_ext=img.ext, **geom)
    if getattr(shape, "has_table", False) and shape.has_table:
        return Block(id="", kind="table", paragraphs=_table_paragraphs(shape.table),
                     shape_xml=xml, **geom)
    if getattr(shape, "has_chart", False) and shape.has_chart:
        return Block(id="", kind="chart", paragraphs=[], shape_xml=xml, **geom)
    if shape.has_text_frame:
        paras = _paragraphs(shape.text_frame)
        if paras:
            return Block(id="", kind="text", paragraphs=paras,
                         font_pt=_max_font(shape.text_frame), **geom)
    return None


ROW_TOLERANCE = 137160  # 0.15 inch: các ô lệch nhau ít hơn mức này coi là cùng hàng


def reading_order(blocks: list[Block]) -> list[Block]:
    """Sắp theo hàng (top gần nhau thì cùng hàng), trong hàng sắp trái → phải."""
    rows: list[list[Block]] = []
    for b in sorted(blocks, key=lambda b: b.top):
        if rows and b.top - rows[-1][0].top <= ROW_TOLERANCE:
            rows[-1].append(b)
        else:
            rows.append([b])
    return [b for row in rows for b in sorted(row, key=lambda b: b.left)]


def extract_deck(path: Path) -> list[SourceSlide]:
    prs = Presentation(str(path))
    slides = []
    for no, slide in enumerate(prs.slides, start=1):
        blocks = [b for b in (_block_from(sh) for sh in slide.shapes) if b is not None]
        blocks = reading_order(blocks)
        for n, b in enumerate(blocks, start=1):
            b.id = f"s{no}b{n}"
        notes = []
        if slide.has_notes_slide:
            notes = _paragraphs(slide.notes_slide.notes_text_frame)
        slides.append(SourceSlide(no=no, blocks=blocks, notes=notes,
                                  width=prs.slide_width, height=prs.slide_height))
    return slides


def block_text(block: Block) -> str:
    return "\n".join(p.text for p in block.paragraphs)

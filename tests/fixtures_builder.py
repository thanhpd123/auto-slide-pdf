"""Sinh deck và template giả cho test. Không dùng dữ liệu thật nào."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Literal

from PIL import Image
from pptx import Presentation
from pptx.util import Emu, Inches, Pt


def _drop_all_slides(prs) -> None:
    sld_ids = prs.slides._sldIdLst
    for sld_id in list(sld_ids):
        prs.part.drop_rel(sld_id.rId)
        sld_ids.remove(sld_id)


def make_template(path: Path, *, layout_names: list[str] | None = None,
                  sample_slides: int = 0) -> Path:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    if layout_names:
        for layout, name in zip(prs.slide_layouts, layout_names):
            layout.name = name
    for _ in range(sample_slides):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = "Sample"
    prs.save(path)
    return path


def png_bytes(w: int = 400, h: int = 300, color=(30, 120, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


def _box(slide, left, top, width, height, lines, size=18):
    """lines: list[str | tuple[str, int]] — (chữ, cấp)."""
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, line in enumerate(lines):
        text, level = (line, 0) if isinstance(line, str) else line
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = level
        r = p.add_run()
        r.text = text
        r.font.size = Pt(size)
    return tb


LONG = ("This is a deliberately long synthetic bullet used to force the slide "
        "to be split because it cannot fit inside a single body box at all {n}.")


def make_old_deck(path: Path, *, aspect: Literal["16:9", "4:3"] = "16:9") -> Path:
    prs = Presentation()
    if aspect == "16:9":
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    else:
        prs.slide_width, prs.slide_height = Inches(10), Inches(7.5)
    blank = prs.slide_layouts[6]

    def new_slide(n):
        s = prs.slides.add_slide(blank)
        s.notes_slide.notes_text_frame.text = f"Notes {n}"
        return s

    # 1. tiêu đề
    s = new_slide(1)
    _box(s, 1, 2.5, 8, 1.2, ["Synthetic Talk Title"], size=40)
    _box(s, 1, 4, 8, 0.6, ["Presenter Name, MD"], size=20)

    # 2. nhãn chương + tiêu đề + bullet + footer + trích dẫn
    s = new_slide(2)
    _box(s, 0.5, 0.2, 5, 0.4, ["01 · INTRO"], size=12)
    _box(s, 0.5, 0.7, 8, 0.9, ["Why this matters"], size=32)
    tb = _box(s, 0.5, 1.8, 8, 3, ["First point", ("Sub point", 1), "Third point"])
    p = tb.text_frame.paragraphs[0]
    r = p.add_run()
    r.text = " bold part"
    r.font.bold = True
    r2 = p.add_run()
    r2.text = "2"
    r2.font._rPr.set("baseline", "30000")
    _box(s, 0.5, 6.3, 6, 0.4, ["Smith J. J Test 2020;1:1"], size=10)
    _box(s, 7.5, 6.9, 2, 0.4, ["CONF 2026 · 2"], size=10)

    # 3. nhiều chữ, buộc phải chia
    s = new_slide(3)
    _box(s, 0.5, 0.2, 5, 0.4, ["01 · INTRO"], size=12)
    _box(s, 0.5, 0.7, 8, 0.9, ["A very dense slide"], size=32)
    _box(s, 0.5, 1.6, 9, 5.5, [LONG.format(n=i) for i in range(14)], size=14)

    # 4. bảng
    s = new_slide(4)
    _box(s, 0.5, 0.2, 5, 0.4, ["02 · METHODS"], size=12)
    _box(s, 0.5, 0.7, 8, 0.9, ["Study table"], size=32)
    tbl = s.shapes.add_table(3, 3, Inches(0.5), Inches(1.8), Inches(8), Inches(2)).table
    for c, h in enumerate(["Group", "Count", "Rate"]):
        tbl.cell(0, c).text = h
    for rix in (1, 2):
        for c in range(3):
            tbl.cell(rix, c).text = f"r{rix}c{c}"

    # 5. chữ + ảnh
    s = new_slide(5)
    _box(s, 0.5, 0.7, 8, 0.9, ["Picture slide"], size=32)
    _box(s, 0.5, 1.8, 4, 2, ["Short bullet one", "Short bullet two"])
    s.shapes.add_picture(io.BytesIO(png_bytes()), Inches(5), Inches(1.8), Inches(4), Inches(3))

    # 6. nhóm hình vẽ tay
    s = new_slide(6)
    _box(s, 0.5, 0.7, 8, 0.9, ["Hand drawn chart"], size=32)
    grp = s.shapes.add_group_shape()
    from pptx.enum.shapes import MSO_SHAPE
    for i, label in enumerate(["40%", "25%", "10%"]):
        grp.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(2 + i), Inches(4 - i), Inches(0.6))
        lb = grp.shapes.add_textbox(Inches(5.5), Inches(2 + i), Inches(1), Inches(0.6))
        lb.text_frame.text = label

    # 7. cảm ơn
    s = new_slide(7)
    _box(s, 2, 3, 6, 1.2, ["Thank you"], size=44)

    prs.save(path)
    return path


DGM_NS = "http://schemas.openxmlformats.org/drawingml/2006/diagram"


def add_fake_smartart(slide, texts: list[str]) -> None:
    """Thêm một graphicFrame kiểu SmartArt trỏ tới part dữ liệu chứa các chữ cho sẵn."""
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI
    from pptx.oxml import parse_xml
    pts = "".join(f'<dgm:pt modelId="{i}"><dgm:t><a:bodyPr/><a:p><a:r><a:t>{t}</a:t></a:r></a:p></dgm:t></dgm:pt>'
                  for i, t in enumerate(texts, start=1))
    blob = (f'<dgm:dataModel xmlns:dgm="{DGM_NS}" '
            f'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dgm:ptLst>{pts}</dgm:ptLst>'
            f'</dgm:dataModel>').encode()
    pkg = slide.part.package
    part = Part(PackURI(pkg.next_partname("/ppt/diagrams/data%d.xml")),
                "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml", pkg, blob)
    rid = slide.part.relate_to(part, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/diagramData")
    xml = (
        '<p:graphicFrame xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<p:nvGraphicFramePr><p:cNvPr id="50" name="Diagram 1"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        '<p:xfrm><a:off x="914400" y="1828800"/><a:ext cx="5486400" cy="2743200"/></p:xfrm>'
        f'<a:graphic><a:graphicData uri="{DGM_NS}"><dgm:relIds xmlns:dgm="{DGM_NS}" '
        f'r:dm="{rid}" r:lo="{rid}" r:qs="{rid}" r:cs="{rid}"/></a:graphicData></a:graphic></p:graphicFrame>')
    slide.shapes._spTree.append(parse_xml(xml))

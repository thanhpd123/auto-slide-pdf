"""Kiểm thử chất lượng bố cục slide (tiêu đề, chữ viết tắt, sơ đồ tách vùng)."""
from __future__ import annotations

import pytest
from pptx import Presentation
from pptx.util import Inches

from fixtures_builder import _box
from autoslide.analyze import _guess_roles, fallback_plan
from autoslide.build import build_deck
from autoslide.extract import extract_deck
from autoslide.fit import fits
from autoslide.model import (LINE_BREAK, Block, BlockRole, Paragraph, Placement,
                             Run, SlidePlan, SourceSlide)
from autoslide.render import find_overflows, find_soffice, to_pdf
from autoslide.template import read_layouts
from autoslide.verify import verify_text


def _blk(bid: str, paras: list[str], top_in: float, font: float = 18,
         left_in: float = 0.5, w_in: float = 8.0, h_in: float = 0.8) -> Block:
    return Block(
        id=bid, kind="text",
        paragraphs=[Paragraph([Run(t)]) for t in paras],
        left=int(Inches(left_in)), top=int(Inches(top_in)),
        width=int(Inches(w_in)), height=int(Inches(h_in)),
        font_pt=font,
    )


def _slide(blocks: list[Block], no: int = 3) -> SourceSlide:
    return SourceSlide(no=no, blocks=blocks, notes=[],
                       width=int(Inches(13.333)), height=int(Inches(7.5)))


# ---------- 1. Đoán tiêu đề & đo tràn ô tiêu đề ----------

def test_multi_paragraph_block_never_guessed_as_title():
    s = _slide([
        _blk("s3b1", ["Key Takeaways"], top_in=0.3, font=20),
        _blk("s3b2", ["First major point.", "Second major point.", "Third major point."],
             top_in=1.4, font=32, h_in=2.5),
    ])
    roles = _guess_roles(s)
    assert roles["s3b1"] == "title"
    assert roles["s3b2"] == "body"

    # Ngay cả khi chỉ có khối nhiều đoạn ở nửa trên slide, cũng không được gán title
    s_only_multi = _slide([
        _blk("s3b1", ["Line one of body", "Line two of body", "Line three of body"],
             top_in=0.8, font=28, h_in=2.5),
    ])
    assert _guess_roles(s_only_multi)["s3b1"] == "body"


def test_top_short_heading_beats_bigger_lower_callout():
    s = _slide([
        _blk("s3b1", ["Overview of Treatment"], top_in=0.35, font=18),
        _blk("s3b2", ["A big emphasized callout placed lower on the slide"],
             top_in=2.2, font=34, h_in=1.2),
        _blk("s3b3", ["Supporting detail line"], top_in=4.0, font=16),
    ])
    roles = _guess_roles(s)
    assert roles["s3b1"] == "title"
    assert roles["s3b2"] == "body"


def test_top_short_heading_beats_multi_sentence_block_in_top_band():
    s = _slide([
        _blk("s3b1", ["Clinical Summary"], top_in=0.25, font=20),
        _blk("s3b2", [
            "First sentence of a big callout. Second sentence adds detail. Third sentence concludes it."
        ], top_in=1.0, font=30, h_in=1.5),
    ])
    roles = _guess_roles(s)
    assert roles["s3b1"] == "title"
    assert roles["s3b2"] == "body"


def test_overflowing_title_moves_excess_to_body_and_verifies_text(template_path, tmp_path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.3, 10, 2.5, [
        "Short Main Title",
        "Overflow paragraph one that should move into the body area.",
        "Overflow paragraph two that also cannot fit inside the title box.",
        "Overflow paragraph three pushed down to keep title clean.",
    ], size=28)
    _box(s, 0.5, 3.2, 10, 2.0, ["Original body bullet one", "Original body bullet two"], size=18)
    deck = tmp_path / "ov_title.pptx"
    prs.save(deck)

    slides = extract_deck(deck)
    layouts = read_layouts(template_path)
    # Cố tình ép khối nhiều đoạn vào ô title (như khi AI chọn nhầm)
    ids = [b.id for b in slides[0].blocks]
    plan = SlidePlan(
        layout_index=1,
        roles=[BlockRole(block_id=ids[0], role="title"), BlockRole(block_id=ids[1], role="body")],
        placements=[Placement(block_id=ids[0], placeholder_idx=0), Placement(block_id=ids[1], placeholder_idx=1)],
    )
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, slides, [plan], out)

    check = verify_text(deck, out, dropped=res.dropped_texts,
                        allowed_suffixes=(" (tiếp)",), split_pieces=res.split_pieces)
    assert check.ok, check

    out_prs = Presentation(out)
    title_ph = next(p for p in layouts[1].placeholders if p.kind == "title")
    out_slide = out_prs.slides[0]
    out_title_paras = [Paragraph([Run(p.text)], p.level)
                       for p in out_slide.shapes.title.text_frame.paragraphs]
    assert fits(out_title_paras, title_ph)
    body_text = "\n".join(
        p.text for sl in out_prs.slides for ph in sl.placeholders
        if ph.placeholder_format.idx == 1 and ph.has_text_frame
        for p in ph.text_frame.paragraphs
    )
    assert "Overflow paragraph one" in body_text
    assert body_text.index("Overflow paragraph one") < body_text.index("Original body bullet one")

    if find_soffice() is not None:
        assert find_overflows(out, to_pdf(out, tmp_path / "pdf")) == []


def test_overflowing_single_paragraph_title_splits_by_sentence(template_path, tmp_path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    long_title = (
        "Concise heading sentence. "
        "Second sentence carries detailed background information about the study design. "
        "Third sentence describes the primary outcome measure in full detail. "
        "Fourth sentence summarizes the secondary findings across all subgroups. "
        "Fifth sentence wraps up the long block that must not overflow the title."
    )
    _box(s, 0.5, 0.3, 10, 2.5, [long_title], size=28)
    _box(s, 0.5, 3.2, 10, 1.5, ["Existing body bullet"], size=18)
    deck = tmp_path / "ov_title_sent.pptx"
    prs.save(deck)

    slides = extract_deck(deck)
    layouts = read_layouts(template_path)
    ids = [b.id for b in slides[0].blocks]
    plan = SlidePlan(
        layout_index=1,
        roles=[BlockRole(block_id=ids[0], role="title"), BlockRole(block_id=ids[1], role="body")],
        placements=[Placement(block_id=ids[0], placeholder_idx=0), Placement(block_id=ids[1], placeholder_idx=1)],
    )
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, slides, [plan], out)

    check = verify_text(deck, out, dropped=res.dropped_texts,
                        allowed_suffixes=(" (tiếp)",), split_pieces=res.split_pieces)
    assert check.ok, check

    out_prs = Presentation(out)
    title_ph = next(p for p in layouts[1].placeholders if p.kind == "title")
    out_title_paras = [Paragraph([Run(p.text)], p.level)
                       for p in out_prs.slides[0].shapes.title.text_frame.paragraphs]
    assert fits(out_title_paras, title_ph)
    assert "Fifth sentence" not in out_prs.slides[0].shapes.title.text


def test_overflowing_title_with_soft_line_break_splits_cleanly(template_path, tmp_path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(10), Inches(2.5))
    p = tb.text_frame.paragraphs[0]
    for i, part in enumerate([
        "Main Title Line",
        "Extra subtitle line one that overflows title box",
        "Extra subtitle line two that also overflows title box",
        "Extra subtitle line three that must move to body",
    ]):
        if i > 0:
            p.add_line_break()
        r = p.add_run()
        r.text = part
    _box(s, 0.5, 3.2, 10, 1.5, ["Normal body"], size=18)
    deck = tmp_path / "ov_title_br.pptx"
    prs.save(deck)

    slides = extract_deck(deck)
    layouts = read_layouts(template_path)
    ids = [b.id for b in slides[0].blocks]
    plan = SlidePlan(
        layout_index=1,
        roles=[BlockRole(block_id=ids[0], role="title"), BlockRole(block_id=ids[1], role="body")],
        placements=[Placement(block_id=ids[0], placeholder_idx=0), Placement(block_id=ids[1], placeholder_idx=1)],
    )
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, slides, [plan], out)

    check = verify_text(deck, out, dropped=res.dropped_texts,
                        allowed_suffixes=(" (tiếp)",), split_pieces=res.split_pieces)
    assert check.ok, check
    title_ph = next(p for p in layouts[1].placeholders if p.kind == "title")
    out_prs = Presentation(out)
    out_title_paras = [Paragraph([Run(p.text)], p.level)
                       for p in out_prs.slides[0].shapes.title.text_frame.paragraphs]
    assert fits(out_title_paras, title_ph)


# ---------- 2. Chữ viết tắt dạng từng chữ cái lớn ----------

def test_acronym_single_letter_not_guessed_as_title():
    s = _slide([
        _blk("s3b1", ["SMART Goals"], top_in=0.3, font=24),
        _blk("s3b2", ["S"], top_in=1.2, font=44, left_in=0.5, w_in=0.8, h_in=0.8),
        _blk("s3b3", ["Specific target clearly defined"], top_in=1.25, font=18, left_in=1.5, w_in=9.0, h_in=0.7),
        _blk("s3b4", ["M"], top_in=2.3, font=44, left_in=0.5, w_in=0.8, h_in=0.8),
        _blk("s3b5", ["Measurable indicators"], top_in=2.35, font=18, left_in=1.5, w_in=9.0, h_in=0.7),
    ])
    roles = _guess_roles(s)
    assert roles["s3b1"] == "title"
    assert roles["s3b2"] == "body"


def test_vertical_acronym_rows_merged_not_separate_bullets(template_path, tmp_path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.3, 10, 0.8, ["FAST Check"], size=32)
    rows = [
        ("F", "Face drooping on one side"),
        ("A", "Arm weakness or numbness"),
        ("S", "Speech difficulty"),
        ("T", "Time to call emergency"),
    ]
    for i, (letter, desc) in enumerate(rows):
        y = 1.6 + i * 1.1
        _box(s, 0.5, y, 0.8, 0.8, [letter], size=36)
        _box(s, 1.5, y + 0.1, 9.5, 0.7, [desc], size=18)
    deck = tmp_path / "fast.pptx"
    prs.save(deck)

    slides = extract_deck(deck)
    layouts = read_layouts(template_path)
    plan = fallback_plan(slides[0], layouts)
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, slides, [plan], out)

    check = verify_text(deck, out, dropped=res.dropped_texts, allowed_suffixes=(" (tiếp)",),
                        split_pieces=res.split_pieces, joined_pieces=res.joined_pieces)
    assert check.ok, check

    out_slide = Presentation(out).slides[0]
    body_paras = [p for ph in out_slide.placeholders if ph.placeholder_format.idx != 0 and ph.has_text_frame
                  for p in ph.text_frame.paragraphs if p.text.strip()]
    assert [p.text for p in body_paras] == [f"{l} {d}" for l, d in rows]
    assert all(p.runs[0].font.bold for p in body_paras)


def test_vertical_acronym_prefix_letter_joins_without_space(template_path, tmp_path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.3, 10, 0.8, ["Goal Design"], size=32)
    rows = [
        ("S", "pecific — clear objective"),
        ("M", "easurable — track progress"),
        ("A", "chievable — realistic plan"),
    ]
    for i, (letter, tail) in enumerate(rows):
        y = 1.6 + i * 1.1
        _box(s, 0.5, y, 0.7, 0.8, [letter], size=36)
        _box(s, 1.3, y + 0.1, 9.5, 0.7, [tail], size=18)
    deck = tmp_path / "smart_prefix.pptx"
    prs.save(deck)

    slides = extract_deck(deck)
    layouts = read_layouts(template_path)
    plan = fallback_plan(slides[0], layouts)
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, slides, [plan], out)

    check = verify_text(deck, out, dropped=res.dropped_texts, allowed_suffixes=(" (tiếp)",),
                        split_pieces=res.split_pieces, joined_pieces=res.joined_pieces)
    assert check.ok, check

    out_slide = Presentation(out).slides[0]
    body_paras = [p.text for ph in out_slide.placeholders if ph.placeholder_format.idx != 0 and ph.has_text_frame
                  for p in ph.text_frame.paragraphs if p.text.strip()]
    assert body_paras == [f"{l}{t}" for l, t in rows]


def test_horizontal_spelled_acronym_letters_merged_into_one_line(template_path, tmp_path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.3, 10, 0.8, ["Core Framework"], size=32)
    for i, ch in enumerate("SMART"):
        _box(s, 1.0 + i * 0.9, 1.8, 0.7, 0.8, [ch], size=40)
    _box(s, 0.5, 3.2, 10, 1.0, ["A standard method for setting clear milestones."], size=18)
    deck = tmp_path / "horiz_acronym.pptx"
    prs.save(deck)

    slides = extract_deck(deck)
    layouts = read_layouts(template_path)
    plan = fallback_plan(slides[0], layouts)
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, slides, [plan], out)

    check = verify_text(deck, out, dropped=res.dropped_texts, allowed_suffixes=(" (tiếp)",),
                        split_pieces=res.split_pieces, joined_pieces=res.joined_pieces)
    assert check.ok, check

    out_slide = Presentation(out).slides[0]
    body_paras = [p.text for ph in out_slide.placeholders if ph.placeholder_format.idx != 0 and ph.has_text_frame
                  for p in ph.text_frame.paragraphs if p.text.strip()]
    assert len(body_paras) == 2
    assert body_paras[0] in ("SMART", "S M A R T")


def test_verify_text_rejects_forged_joined_pieces(old_deck_path, tmp_path):
    import shutil
    out = tmp_path / "forged.pptx"
    shutil.copy(old_deck_path, out)
    prs = Presentation(out)
    prs.slides[6].shapes.add_textbox(0, 0, Inches(2), Inches(1)).text_frame.text = "Thank forged"
    prs.save(out)
    check = verify_text(old_deck_path, out, dropped=set(), allowed_suffixes=(),
                        joined_pieces={"Thank forged": ["Thank you"]})
    assert not check.ok


# ---------- 3. Slide giữ bố cục sơ đồ tách vùng với chữ ----------

def _boxes_overlap(a, b) -> bool:
    return not (a.left + a.width <= b.left or b.left + b.width <= a.left
                or a.top + a.height <= b.top or b.top + b.height <= a.top)


def _diagram_with_text_deck(tmp_path):
    import io
    from fixtures_builder import png_bytes
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.3, 10, 0.8, ["Diagram and Notes"], size=32)
    _box(s, 0.5, 1.4, 5, 1.2, ["Key clinical takeaway for this diagram."], size=18)
    for k, x in enumerate((0.5, 4.5, 8.5)):
        s.shapes.add_picture(io.BytesIO(png_bytes(200, 150)), Inches(x), Inches(3.0), Inches(3.0), Inches(2.0))
        _box(s, x, 5.1, 3.0, 0.4, [f"Node {k}"], size=14)
        _box(s, x, 5.6, 3.0, 0.4, [f"Detail {k}"], size=12)
    _box(s, 0.5, 6.6, 11, 0.4, ["Smith J et al. J Test 2022;5:10-20"], size=10)
    deck = tmp_path / "diag_text.pptx"
    prs.save(deck)
    return deck


def test_drawing_does_not_overlap_body_text_when_coexisting(template_path, tmp_path):
    from autoslide.analyze import DRAWING
    from autoslide.build_media import MediaPlacer
    deck = _diagram_with_text_deck(tmp_path)
    slides = extract_deck(deck)
    s = slides[0]
    roles = []
    placements = []
    for b in s.blocks:
        t = b.paragraphs[0].text if b.paragraphs else ""
        if t == "Diagram and Notes":
            roles.append(BlockRole(block_id=b.id, role="title"))
            placements.append(Placement(block_id=b.id, placeholder_idx=0))
        elif t.startswith("Key clinical"):
            roles.append(BlockRole(block_id=b.id, role="body"))
            placements.append(Placement(block_id=b.id, placeholder_idx=1))
        elif "Smith J" in t:
            roles.append(BlockRole(block_id=b.id, role="citation"))
            placements.append(Placement(block_id=b.id, placeholder_idx=-1))
        else:
            roles.append(BlockRole(block_id=b.id, role="other" if b.kind != "text" else "body"))
            placements.append(Placement(block_id=b.id, placeholder_idx=DRAWING))
    plan = SlidePlan(layout_index=1, roles=roles, placements=placements)
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, slides, [plan], out, media=MediaPlacer(Presentation(deck)))
    check = verify_text(deck, out, dropped=res.dropped_texts, allowed_suffixes=(" (tiếp)",),
                        split_pieces=res.split_pieces, joined_pieces=res.joined_pieces)
    assert check.ok, check

    sl = Presentation(out).slides[0]
    grp = next(sh for sh in sl.shapes if sh.shape_type == 6)
    body = next(sh for sh in sl.placeholders if sh.placeholder_format.idx == 1)
    cite = next(sh for sh in sl.shapes if sh.has_text_frame and "Smith J" in sh.text_frame.text)
    assert not _boxes_overlap(body, grp)
    assert not _boxes_overlap(cite, grp)
    assert not _boxes_overlap(sl.shapes.title, grp)


def test_drawing_does_not_overlap_small_body_placeholder_citation(template_path, tmp_path):
    from autoslide.analyze import DRAWING
    from autoslide.build_media import MediaPlacer
    deck = _diagram_with_text_deck(tmp_path)
    slides = extract_deck(deck)
    s = slides[0]
    # Layout 7 = Content with Caption: idx=0 title, idx=1 body chính, idx=2 body nhỏ (chú thích)
    roles = []
    placements = []
    for b in s.blocks:
        t = b.paragraphs[0].text if b.paragraphs else ""
        if t == "Diagram and Notes":
            roles.append(BlockRole(block_id=b.id, role="title"))
            placements.append(Placement(block_id=b.id, placeholder_idx=0))
        elif "Smith J" in t:
            roles.append(BlockRole(block_id=b.id, role="citation"))
            placements.append(Placement(block_id=b.id, placeholder_idx=2))
        else:
            roles.append(BlockRole(block_id=b.id, role="other" if b.kind != "text" else "body"))
            placements.append(Placement(block_id=b.id, placeholder_idx=DRAWING))
    plan = SlidePlan(layout_index=7, roles=roles, placements=placements)
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, slides, [plan], out, media=MediaPlacer(Presentation(deck)))
    check = verify_text(deck, out, dropped=res.dropped_texts, allowed_suffixes=(" (tiếp)",),
                        split_pieces=res.split_pieces, joined_pieces=res.joined_pieces)
    assert check.ok, check

    sl = Presentation(out).slides[0]
    grp = next(sh for sh in sl.shapes if sh.shape_type == 6)
    small_ph = next(sh for sh in sl.placeholders if sh.placeholder_format.idx == 2)
    assert not _boxes_overlap(small_ph, grp)
    assert not _boxes_overlap(sl.shapes.title, grp)


def test_drawing_does_not_overlap_unplaced_section_label(template_path, tmp_path):
    from autoslide.analyze import DRAWING
    from autoslide.build_media import MediaPlacer
    deck = _diagram_with_text_deck(tmp_path)
    prs = Presentation(deck)
    _box(prs.slides[0], 0.5, 0.05, 5, 0.3, ["01 · OVERVIEW"], size=11)
    prs.save(deck)
    slides = extract_deck(deck)
    s = slides[0]
    roles = []
    placements = []
    for b in s.blocks:
        t = b.paragraphs[0].text if b.paragraphs else ""
        if t == "01 · OVERVIEW":
            roles.append(BlockRole(block_id=b.id, role="section_label"))
        elif t == "Diagram and Notes":
            roles.append(BlockRole(block_id=b.id, role="title"))
            placements.append(Placement(block_id=b.id, placeholder_idx=0))
        elif "Smith J" in t:
            roles.append(BlockRole(block_id=b.id, role="citation"))
            placements.append(Placement(block_id=b.id, placeholder_idx=-1))
        else:
            roles.append(BlockRole(block_id=b.id, role="other" if b.kind != "text" else "body"))
            placements.append(Placement(block_id=b.id, placeholder_idx=DRAWING))
    plan = SlidePlan(layout_index=5, roles=roles, placements=placements)  # Title Only
    out = tmp_path / "out.pptx"
    # section_layout=None -> nhãn chương phải đặt dưới dạng ô chữ phụ, không được đè lên sơ đồ hay tiêu đề
    res = build_deck(template_path, slides, [plan], out, section_layout=None,
                     media=MediaPlacer(Presentation(deck)))
    sl = Presentation(out).slides[0]
    grp = next(sh for sh in sl.shapes if sh.shape_type == 6)
    lbl = next(sh for sh in sl.shapes if sh.has_text_frame and "01 · OVERVIEW" in sh.text_frame.text)
    assert not _boxes_overlap(lbl, grp)
    assert not _boxes_overlap(sl.shapes.title, grp)


def test_drawing_drops_placeholder_tag_and_preserves_geometry(template_path, tmp_path):
    from autoslide.analyze import DRAWING
    from autoslide.build_media import MediaPlacer
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Placeholder in diagram"
    body = s.placeholders[1]
    body.text = "Inherited body box text"
    # Thêm vài nhãn nữa để dựng drawing
    _box(s, 0.5, 5.0, 4, 0.6, ["Extra label"], size=16)
    deck = tmp_path / "ph_diag.pptx"
    prs.save(deck)

    slides = extract_deck(deck)
    s0 = slides[0]
    roles, placements = [], []
    for b in s0.blocks:
        t = b.paragraphs[0].text if b.paragraphs else ""
        if t == "Placeholder in diagram":
            roles.append(BlockRole(block_id=b.id, role="title"))
            placements.append(Placement(block_id=b.id, placeholder_idx=0))
        else:
            roles.append(BlockRole(block_id=b.id, role="body"))
            placements.append(Placement(block_id=b.id, placeholder_idx=DRAWING))
    plan = SlidePlan(layout_index=5, roles=roles, placements=placements)
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, slides, [plan], out, media=MediaPlacer(Presentation(deck)))
    check = verify_text(deck, out, dropped=res.dropped_texts, allowed_suffixes=(),
                        split_pieces=res.split_pieces, joined_pieces=res.joined_pieces)
    assert check.ok, check
    grp = next(sh for sh in Presentation(out).slides[0].shapes if sh.shape_type == 6)
    assert grp._element.find(".//" + P + "ph") is None
    for child in list(grp._element):
        if child.tag in (P + "sp", P + "pic", P + "graphicFrame"):
            ext = child.find(".//" + A + "ext")
            assert ext is not None and int(ext.get("cx", "0")) > 0 and int(ext.get("cy", "0")) > 0



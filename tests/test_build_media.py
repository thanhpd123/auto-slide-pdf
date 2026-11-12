import io

import pytest
from pptx import Presentation
from pptx.util import Inches

from fixtures_builder import make_old_deck, png_bytes
from plans import SECTION_LAYOUT, fixture_plans
from autoslide.build import build_deck
from autoslide.build_media import MediaPlacer, content_area, crop_fractions, fit_box
from autoslide.extract import extract_deck
from autoslide.template import read_layouts
from autoslide.verify import verify_text

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _build(template_path, deck, tmp_path, plans=None, slides=None):
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, slides or extract_deck(deck), plans or fixture_plans(), out,
                     section_layout=SECTION_LAYOUT, media=MediaPlacer(Presentation(deck)))
    return out, res


def _slide_titled(path, title):
    for s in Presentation(path).slides:
        if s.shapes.title is not None and s.shapes.title.text == title:
            return s
    raise AssertionError(title)


def test_crop_fractions_wide_into_square():
    assert crop_fractions(400, 200, 100, 100) == pytest.approx((0.25, 0, 0.25, 0))
    assert crop_fractions(200, 400, 100, 100) == pytest.approx((0, 0.25, 0, 0.25))


def test_fit_box_centers():
    assert fit_box(200, 100, (0, 0, 100, 100)) == (0, 25, 100, 50)


def test_place_picture_not_distorted(template_path, old_deck_path, tmp_path):
    out, _ = _build(template_path, old_deck_path, tmp_path)
    s = _slide_titled(out, "Picture slide")
    pics = [sh for sh in s.shapes if sh._element.find(".//" + A + "blip") is not None]
    assert len(pics) == 1
    pic = pics[0]
    shown_w = 400 * (1 - pic.crop_left - pic.crop_right)
    shown_h = 300 * (1 - pic.crop_top - pic.crop_bottom)
    assert shown_w / shown_h == pytest.approx(pic.width / pic.height, rel=0.01)


def test_table_copied_with_text(template_path, old_deck_path, tmp_path):
    out, _ = _build(template_path, old_deck_path, tmp_path)
    s = _slide_titled(out, "Study table")
    tables = [sh for sh in s.shapes if getattr(sh, "has_table", False) and sh.has_table]
    assert tables and tables[0].table.cell(1, 1).text == "r1c1"


def test_full_text_roundtrip_with_media(template_path, old_deck_path, tmp_path):
    out, res = _build(template_path, old_deck_path, tmp_path)
    check = verify_text(old_deck_path, out, dropped=res.dropped_texts,
                        allowed_suffixes=(" (tiếp)",), split_pieces=res.split_pieces)
    assert check.ok, check


def test_group_scaled_into_area_keeps_aspect(template_path, old_deck_43_path, tmp_path):
    out, _ = _build(template_path, old_deck_43_path, tmp_path)
    src_grp = next(b for b in extract_deck(old_deck_43_path)[5].blocks if b.kind == "group")
    s = _slide_titled(out, "Hand drawn chart")
    grp = next(sh for sh in s.shapes if sh._element.tag == P + "grpSp")
    assert grp.width / grp.height == pytest.approx(src_grp.width / src_grp.height, rel=0.01)
    layout = read_layouts(template_path)[fixture_plans()[5].layout_index]
    prs = Presentation(out)
    l, t, w, h = content_area(layout, prs.slide_width, prs.slide_height)
    assert grp.left >= l and grp.top >= t
    assert grp.left + grp.width <= l + w + 1 and grp.top + grp.height <= t + h + 1


def test_group_with_picture_inside_keeps_image(template_path, tmp_path):
    deck = make_old_deck(tmp_path / "g.pptx")
    prs = Presentation(deck)
    s6 = prs.slides[5]
    grp = next(sh for sh in s6.shapes if sh.shape_type == 6)
    grp.shapes.add_picture(io.BytesIO(png_bytes(50, 50, (200, 0, 0))), Inches(7), Inches(2))
    prs.save(deck)
    out, _ = _build(template_path, deck, tmp_path)
    s = _slide_titled(out, "Hand drawn chart")
    blips = s._element.findall(".//" + A + "blip")
    assert blips
    for b in blips:
        part = s.part.related_part(b.get(R + "embed"))
        assert part.blob[:4] == b"\x89PNG"


def test_copied_shape_ids_unique(template_path, old_deck_path, tmp_path):
    out, _ = _build(template_path, old_deck_path, tmp_path)
    for s in Presentation(out).slides:
        ids = [el.get("id") for el in s._element.iter(P + "cNvPr")]
        assert len(ids) == len(set(ids))


def _overlap(a, b):
    return not (a.left + a.width <= b.left or b.left + b.width <= a.left or
                a.top + a.height <= b.top or b.top + b.height <= a.top)


def _multi_media_deck(tmp_path, n_pics=3, with_group=False):
    from fixtures_builder import _box
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.7, 8, 0.9, ["Many pictures"], size=32)
    _box(s, 0.5, 1.8, 4, 2, ["Bullet A", "Bullet B"])
    for i in range(n_pics):
        s.shapes.add_picture(io.BytesIO(png_bytes(400, 300)), Inches(5 + i), Inches(2), Inches(2), Inches(1.5))
    if with_group:
        from pptx.enum.shapes import MSO_SHAPE
        g = s.shapes.add_group_shape()
        g.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(6), Inches(5), Inches(2), Inches(1))
    path = tmp_path / "multi.pptx"
    prs.save(path)
    return path


def _media_shapes(slide):
    return [sh for sh in slide.shapes
            if sh._element.find(".//" + A + "blip") is not None or sh._element.tag == P + "grpSp"]


def test_several_pictures_with_one_picture_placeholder(template_path, tmp_path):
    from autoslide.analyze import fallback_plan
    deck = _multi_media_deck(tmp_path, n_pics=3)
    slides = extract_deck(deck)
    plan = fallback_plan(slides[0], read_layouts(template_path))
    out, res = _build(template_path, deck, tmp_path, plans=[plan], slides=slides)
    s = Presentation(out).slides[0]
    media = _media_shapes(s)
    assert len(media) == 3
    for i, a in enumerate(media):
        for b in media[i + 1:]:
            assert not _overlap(a, b)
    texts = [sh for sh in s.shapes if sh.has_text_frame and "Bullet A" in sh.text_frame.text]
    assert texts and not any(_overlap(texts[0], m) for m in media)


def test_media_next_to_text_without_media_placeholder(template_path, tmp_path):
    from autoslide.model import BlockRole, Placement, SlidePlan
    deck = _multi_media_deck(tmp_path, n_pics=1, with_group=True)
    slides = extract_deck(deck)
    ids = [b.id for b in slides[0].blocks]
    kinds = {b.id: b.kind for b in slides[0].blocks}
    plan = SlidePlan(layout_index=1,
                     roles=[BlockRole(block_id=i, role="title" if i == ids[0] else ("body" if kinds[i] == "text" else "other")) for i in ids],
                     placements=[Placement(block_id=i, placeholder_idx=0 if i == ids[0] else (1 if kinds[i] == "text" else -1)) for i in ids])
    out, _ = _build(template_path, deck, tmp_path, plans=[plan], slides=slides)
    s = Presentation(out).slides[0]
    media = _media_shapes(s)
    assert len(media) == 2
    body = next(sh for sh in s.shapes if sh.has_text_frame and "Bullet A" in sh.text_frame.text)
    assert not any(_overlap(body, m) for m in media)
    assert not _overlap(media[0], media[1])


def _smartart_deck(tmp_path):
    from fixtures_builder import _box, add_fake_smartart
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.5, 8, 0.9, ["Process"], size=32)
    add_fake_smartart(s, ["Step A", "Step B"])
    path = tmp_path / "sa.pptx"
    prs.save(path)
    return path


def test_smartart_extracted_copied_and_verified(template_path, tmp_path):
    from autoslide.analyze import fallback_plan
    from autoslide.extract import block_text
    deck = _smartart_deck(tmp_path)
    slides = extract_deck(deck)
    others = [b for b in slides[0].blocks if b.kind == "other"]
    assert others and "Step A" in block_text(others[0])
    plan = fallback_plan(slides[0], read_layouts(template_path))
    out, res = _build(template_path, deck, tmp_path, plans=[plan], slides=slides)
    check = verify_text(deck, out, dropped=res.dropped_texts, allowed_suffixes=(), split_pieces=res.split_pieces)
    assert check.ok, check
    assert any("SmartArt" in m for _, m in res.flagged)
    s = Presentation(out).slides[0]
    rel_ids = [el.get(R + "dm") for el in s._element.iter() if el.get(R + "dm")]
    assert rel_ids and b"Step A" in s.part.related_part(rel_ids[0]).blob


def test_verify_catches_dropped_smartart(template_path, tmp_path):
    from autoslide.analyze import fallback_plan
    deck = _smartart_deck(tmp_path)
    slides = extract_deck(deck)
    out = tmp_path / "o.pptx"
    res = build_deck(template_path, slides, [fallback_plan(slides[0], read_layouts(template_path))], out)
    check = verify_text(deck, out, dropped=res.dropped_texts, allowed_suffixes=(), split_pieces=res.split_pieces)
    assert "Step A" in check.missing


def test_hyperlink_inside_group_survives(template_path, tmp_path):
    from autoslide.analyze import fallback_plan
    deck = make_old_deck(tmp_path / "h.pptx")
    prs = Presentation(deck)
    grp = next(sh for sh in prs.slides[5].shapes if sh.shape_type == 6)
    tb = grp.shapes.add_textbox(Inches(7), Inches(4), Inches(2), Inches(0.5))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = "link"
    run.hyperlink.address = "https://example.org/x"
    prs.save(deck)
    out, _ = _build(template_path, deck, tmp_path)
    s = _slide_titled(out, "Hand drawn chart")
    links = [el.get(R + "id") for el in s._element.iter(A + "hlinkClick")]
    assert links
    for rid in links:
        rel = s.part.rels[rid]
        assert rel.is_external and rel.target_ref == "https://example.org/x"


def test_table_into_table_placeholder_leaves_no_empty_placeholder(tmp_path, old_deck_path):
    from fixtures_builder import make_template
    from autoslide.analyze import fallback_plan
    tpl = make_template(tmp_path / "tbl.pptx")
    prs = Presentation(tpl)
    layout = prs.slide_layouts[1]
    body = next(ph for ph in layout.placeholders if ph.placeholder_format.idx == 1)
    body._element.find(".//" + P + "ph").set("type", "tbl")
    prs.save(tpl)
    slides = extract_deck(old_deck_path)
    layouts = read_layouts(tpl)
    plan = fallback_plan(slides[3], layouts)
    assert any(p.kind == "table" for p in layouts[plan.layout_index].placeholders)
    out = tmp_path / "o.pptx"
    build_deck(tpl, [slides[3]], [plan], out, media=MediaPlacer(Presentation(old_deck_path)))
    s = Presentation(out).slides[0]
    tables = [sh for sh in s.shapes if getattr(sh, "has_table", False) and sh.has_table]
    assert len(tables) == 1
    assert not [ph for ph in s.placeholders if ph.placeholder_format.type is not None
                and "TABLE" in str(ph.placeholder_format.type)]

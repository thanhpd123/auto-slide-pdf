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

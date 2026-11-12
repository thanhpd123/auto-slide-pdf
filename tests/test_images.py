import json
from pathlib import Path

import httpx
from pptx import Presentation

from fixtures_builder import png_bytes
from plans import SECTION_LAYOUT, fixture_plans
from autoslide.ai.fake import FakeLLM
from autoslide.build import build_deck
from autoslide.extract import extract_deck
from autoslide.images import (ImageVerdict, check_image, choose_images, license_ok,
                              search_commons, slide_wants_image, write_credits)
from autoslide.model import Block, Paragraph, Run, SlidePlan, SourceSlide, BlockRole, Placement
from autoslide.template import read_layouts

DATA = json.loads((Path(__file__).parent / "data" / "commons_search.json").read_text())
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _http():
    def handler(req):
        if req.url.host == "commons.wikimedia.org":
            return httpx.Response(200, json=DATA)
        return httpx.Response(200, content=png_bytes(1600, 1200))
    return httpx.Client(transport=httpx.MockTransport(handler))


def _short_slide():
    b1 = Block(id="s9b1", kind="text", paragraphs=[Paragraph([Run("Short title")])],
               left=0, top=0, width=10, height=10, font_pt=32)
    b2 = Block(id="s9b2", kind="text", paragraphs=[Paragraph([Run("One short bullet")])],
               left=0, top=20, width=10, height=10, font_pt=18)
    return SourceSlide(no=9, blocks=[b1, b2], notes=[], width=100, height=100)


def _pic_plan(query="airplane"):
    # layout 8 = Picture with Caption: title 0, picture 1, body 2
    return SlidePlan(layout_index=8, image_query=query,
                     roles=[BlockRole(block_id="s9b1", role="title"), BlockRole(block_id="s9b2", role="body")],
                     placements=[Placement(block_id="s9b1", placeholder_idx=0),
                                 Placement(block_id="s9b2", placeholder_idx=2)])


def test_license_ok():
    assert license_ok("CC BY-SA 4.0") and license_ok("CC BY 2.0") and license_ok("Public domain")
    assert license_ok("CC0") and not license_ok("CC BY-NC 4.0") and not license_ok("All rights reserved")
    assert not license_ok("CC BY-ND 4.0") and not license_ok("CC BY-NC-SA 3.0")
    assert license_ok("CC BY-SA 3.0 de") and license_ok("PD-USGov")


def test_search_filters_licenses():
    found = search_commons("x", http=_http())
    assert [c.license for c in found] == ["CC BY-SA 4.0", "Public domain"]
    assert found[0].author == "Jane Example"
    assert found[0].file_url.endswith("/thumb/a.jpg")


def test_slide_wants_image_rules(template_path, old_deck_path):
    layouts = read_layouts(template_path)
    slides = extract_deck(old_deck_path)
    plan4 = fixture_plans()[3].model_copy(update={"image_query": "x", "layout_index": 8})
    assert not slide_wants_image(slides[3], plan4, layouts[8])          # có bảng
    plan3 = fixture_plans()[2].model_copy(update={"image_query": "x", "layout_index": 8})
    assert not slide_wants_image(slides[2], plan3, layouts[8])          # > 400 ký tự
    assert slide_wants_image(_short_slide(), _pic_plan(), layouts[8])
    assert not slide_wants_image(_short_slide(), _pic_plan(None), layouts[8])
    assert not slide_wants_image(_short_slide(), _pic_plan().model_copy(update={"layout_index": 1}), layouts[1])


def test_check_image_without_vision_returns_true():
    assert check_image(FakeLLM([]), b"img", "t", "q") is True
    assert check_image(FakeLLM([ImageVerdict(relevant=False, reason="no")], supports_images=True),
                       b"img", "t", "q") is False


def test_choose_images_and_build_inserts_with_credit(template_path, tmp_path):
    layouts = read_layouts(template_path)
    slide, plan = _short_slide(), _pic_plan()
    chosen, credits, flagged = choose_images([slide], [plan], layouts, FakeLLM([]), tmp_path, http=_http())
    assert 9 in chosen and len(credits) == 1
    assert (tmp_path / "images").exists() and any((tmp_path / "images").iterdir())
    assert any("chưa được AI xem lại" in m for _, m in flagged)
    out = tmp_path / "out.pptx"
    build_deck(template_path, [slide], [plan], out, extra_images=chosen)
    s = Presentation(out).slides[0]
    pics = [sh for sh in s.shapes if sh._element.find(".//" + A + "blip") is not None]
    assert len(pics) == 1
    pic = pics[0]
    shown = (1600 * (1 - pic.crop_left - pic.crop_right)) / (1200 * (1 - pic.crop_top - pic.crop_bottom))
    assert abs(shown - pic.width / pic.height) / (pic.width / pic.height) < 0.01
    texts = [sh.text_frame.text for sh in s.shapes if sh.has_text_frame]
    assert any("Jane Example" in t and "CC BY-SA 4.0" in t and "Wikimedia Commons" in t for t in texts)
    path = write_credits(tmp_path / "credits.txt", credits)
    body = path.read_text(encoding="utf-8")
    assert "https://commons.wikimedia.org/wiki/File:Synthetic_open_sample.jpg" in body
    assert "License:  CC BY-SA 4.0" in body and "Used on:  Slide 9" in body

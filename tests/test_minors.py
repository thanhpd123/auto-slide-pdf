"""Các lỗi nhỏ người review đã chỉ ra."""
import io
import shutil
import zipfile

import httpx
import pytest
from pptx import Presentation
from pydantic import BaseModel

from fixtures_builder import png_bytes
from plans import SECTION_LAYOUT, fixture_plans
from autoslide.build import build_deck
from autoslide.extract import extract_deck
from autoslide.model import Paragraph, Run
from autoslide.verify import verify_text


def test_schema_keeps_field_named_title():
    from autoslide.ai.schema import strict_schema

    class M(BaseModel):
        title: str
        default: int

    sch = strict_schema(M)
    assert set(sch["properties"]) == {"title", "default"}
    assert sch["required"] == ["title", "default"]


def test_verify_source_paragraph_ending_with_suffix(old_deck_path, tmp_path):
    from autoslide.verify import normalize
    src = tmp_path / "src.pptx"
    shutil.copy(old_deck_path, src)
    prs = Presentation(src)
    prs.slides[6].shapes.add_textbox(0, 0, 100, 100).text_frame.text = "Results (tiếp)"
    prs.save(src)
    assert verify_text(src, src, dropped=set(), allowed_suffixes=(" (tiếp)",)).ok


def test_label_not_duplicated_when_plan_places_it(template_path, old_deck_path, tmp_path):
    plans = fixture_plans()
    plans[1] = plans[1].model_copy(update={"placements": plans[1].placements + [
        type(plans[1].placements[0])(block_id="s2b1", placeholder_idx=1)]})
    out = tmp_path / "o.pptx"
    build_deck(template_path, extract_deck(old_deck_path), plans, out, section_layout=SECTION_LAYOUT)
    texts = [p.text for s in Presentation(out).slides for sh in s.shapes if sh.has_text_frame
             for p in sh.text_frame.paragraphs]
    assert texts.count("01 · INTRO") == 1


def test_translated_label_variants_make_one_section(template_path, old_deck_path, tmp_path):
    slides = extract_deck(old_deck_path)
    texts = {"s2b1": [Paragraph([Run("01 · GIỚI THIỆU")])], "s3b1": [Paragraph([Run("01 · Giới thiệu")])]}
    out = tmp_path / "o.pptx"
    res = build_deck(template_path, slides, fixture_plans(), out, texts=texts, section_layout=SECTION_LAYOUT)
    assert len(res.section_slides) == 2  # INTRO + METHODS, không phải 3


def test_choose_images_skips_non_image_and_oversize(template_path, tmp_path):
    from test_images import DATA, _pic_plan, _short_slide
    from autoslide.ai.fake import FakeLLM
    from autoslide.images import choose_images
    from autoslide.template import read_layouts
    calls = []

    def handler(req):
        if req.url.host == "commons.wikimedia.org":
            return httpx.Response(200, json=DATA)
        calls.append(str(req.url))
        if "a.jpg" in str(req.url):
            return httpx.Response(200, content=b"<html>not an image</html>")
        return httpx.Response(200, content=png_bytes(1600, 900))
    http = httpx.Client(transport=httpx.MockTransport(handler))
    chosen, credits, _ = choose_images([_short_slide()], [_pic_plan()], read_layouts(template_path),
                                       FakeLLM([]), tmp_path, http=http)
    assert 9 in chosen and credits[0]["license"] == "Public domain"


def test_cli_unexpected_error_is_vietnamese_and_logged(monkeypatch, tmp_path, capsys, template_path, old_deck_path):
    import autoslide.__main__ as cli
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(cli, "restyle", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    code = cli.main(["restyle", "--source", str(old_deck_path), "--template", str(template_path),
                     "--out", str(tmp_path / "o"), "--ai", "gemini"])
    err = capsys.readouterr().err
    assert code == 1 and "Lỗi không mong đợi" in err and "Traceback" not in err
    assert "boom" in (tmp_path / "o" / "loi.log").read_text(encoding="utf-8")


def test_gemini_honors_retry_after(monkeypatch):
    from types import SimpleNamespace
    from autoslide.ai import gemini as g
    from autoslide.model import SlidePlan
    slept = []
    monkeypatch.setattr(g.time, "sleep", lambda s: slept.append(s))
    resp = httpx.Response(429, headers={"retry-after": "7"}, request=httpx.Request("POST", "http://x"))
    err = g.errors.APIError(429, {"error": {"message": "q"}}, response=resp)
    out = [err, fixture_plans()[0].model_dump_json()]

    class Models:
        def generate_content(self, **kw):
            o = out.pop(0)
            if isinstance(o, Exception):
                raise o
            return SimpleNamespace(text=o)
    llm = g.GeminiLLM(api_key="x", model="gemma-x", client=SimpleNamespace(models=Models()))
    llm.complete_json("s", "u", SlidePlan)
    assert slept == [7]


def test_potx_template_produces_pptx(tmp_path, old_deck_path):
    from fixtures_builder import make_template
    from autoslide.analyze import fallback_plan
    from autoslide.template import read_layouts
    tpl = make_template(tmp_path / "t.pptx")
    potx = tmp_path / "t.potx"
    with zipfile.ZipFile(tpl) as zin, zipfile.ZipFile(potx, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(b"presentation.main+xml", b"template.main+xml")
            zout.writestr(item, data)
    slides = extract_deck(old_deck_path)[:1]
    out = tmp_path / "o.pptx"
    build_deck(potx, slides, [fallback_plan(slides[0], read_layouts(potx))], out)
    ct = zipfile.ZipFile(out).read("[Content_Types].xml")
    assert b"presentation.main+xml" in ct and b"template.main+xml" not in ct


def test_citation_not_sent_for_translation(old_deck_path):
    from autoslide.ai.fake import FakeLLM
    from autoslide.translate import TranslatedBlock, TranslationBatch, translate_deck
    s = extract_deck(old_deck_path)[1]
    reply = TranslationBatch(blocks=[TranslatedBlock(block_id=b.id, paragraphs=["VI " + p.text for p in b.paragraphs])
                                     for b in s.blocks if b.kind == "text" and b.id != "s2b4"]
                             + [TranslatedBlock(block_id="s2notes", paragraphs=["VI Notes 2"])])
    llm = FakeLLM([reply, reply])
    texts, _, _ = translate_deck(llm, [s], "vi", [], keep_ids={"s2b4"})
    assert "s2b4" not in llm.calls[0][1] and "s2b4" not in texts


def test_unreadable_picture_format_is_copied_not_crash(template_path, old_deck_path, tmp_path):
    from autoslide.build_media import MediaPlacer
    slides = extract_deck(old_deck_path)
    pic = next(b for b in slides[4].blocks if b.kind == "picture")
    pic.image_blob = b"\x01\x00\x00\x00 not something PIL can open (EMF-like)"
    out = tmp_path / "o.pptx"
    build_deck(template_path, slides, fixture_plans(), out, section_layout=SECTION_LAYOUT,
               media=MediaPlacer(Presentation(old_deck_path)))
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    s = next(s for s in Presentation(out).slides if s.shapes.title is not None and s.shapes.title.text == "Picture slide")
    blips = list(s._element.iter(A + "blip"))
    assert blips and s.part.related_part(blips[0].get(R + "embed")).blob[:4] == b"\x89PNG"


def test_numbered_reference_list_kept_in_number_order(template_path, tmp_path):
    from fixtures_builder import _box
    from pptx.util import Inches
    from autoslide.analyze import fallback_plan
    from autoslide.template import read_layouts
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.4, 10, 0.9, ["References"], size=32)
    _box(s, 0.5, 1.6, 8, 0.6, ["Short body line"], size=18)
    for i in range(4):  # hai cột: 1-4 bên trái, 5-8 bên phải, cùng hàng
        _box(s, 0.5, 4.0 + i * 0.4, 6, 0.4, [f"{i + 1}. Author{i + 1} A et al. J Test 2020;{i + 1}:1-2"], size=9)
        _box(s, 6.8, 4.0 + i * 0.4, 6, 0.4, [f"{i + 5}. Author{i + 5} B et al. J Test 2021;{i + 5}:3-4"], size=9)
    deck = tmp_path / "refs.pptx"
    prs.save(deck)
    slides = extract_deck(deck)
    out = tmp_path / "o.pptx"
    build_deck(template_path, slides, [fallback_plan(slides[0], read_layouts(template_path))], out)
    texts = [p.text for sl in Presentation(out).slides for sh in sl.shapes if sh.has_text_frame
             for p in sh.text_frame.paragraphs if p.text[:2].rstrip(".").isdigit()]
    nums = [int(t.split(".")[0]) for t in texts]
    assert nums == sorted(nums) and len(nums) == 8


def test_previews_replace_old_images(tmp_path):
    import pypdfium2
    from autoslide.render import pdf_to_pngs
    out = tmp_path / "png"
    out.mkdir()
    (out / "slide-99.png").write_bytes(b"old")
    pdf = pypdfium2.PdfDocument.new()
    pdf.new_page(400, 300)
    path = tmp_path / "t.pdf"
    pdf.save(str(path))
    pdf_to_pngs(path, out, width_px=100)
    assert sorted(p.name for p in out.iterdir()) == ["slide-01.png"]

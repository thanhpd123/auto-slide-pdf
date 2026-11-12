"""Soát chữ tràn khung bằng bản render PDF (không cần AI)."""
import pytest
from pptx import Presentation
from pptx.util import Inches, Pt

from autoslide.render import find_soffice


def _deck(tmp_path):
    from autoslide.build import write_paragraphs
    from autoslide.model import Paragraph, Run
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    layout = prs.slide_layouts[6]
    tmp = prs.slides.add_slide(layout)  # tạo ô chữ trên slide tạm rồi chuyển sang layout làm chữ cố định
    foot = tmp.shapes.add_textbox(Inches(0.5), Inches(7.0), Inches(6), Inches(0.4))
    foot.text_frame.text = "STATIC FOOTER TEXT"
    layout.shapes._spTree.append(foot._element)
    sld = prs.slides._sldIdLst[0]
    prs.part.drop_rel(sld.rId)
    prs.slides._sldIdLst.remove(sld)
    ok = prs.slides.add_slide(layout)
    tb = ok.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(2))
    write_paragraphs(tb.text_frame, [Paragraph([Run("Short line that fits")])], size_pt=18)
    bad = prs.slides.add_slide(layout)
    tb = bad.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1))
    write_paragraphs(tb.text_frame, [Paragraph([Run(f"Overflowing line number {i}")]) for i in range(12)],
                     size_pt=18)
    path = tmp_path / "of.pptx"
    prs.save(path)
    return path


@pytest.mark.skipif(find_soffice() is None, reason="Chưa cài LibreOffice")
def test_find_overflows_detects_only_real_overflow(tmp_path):
    from autoslide.render import find_overflows, to_pdf
    deck = _deck(tmp_path)
    assert find_overflows(deck, to_pdf(deck, tmp_path)) == [2]


def test_output_sources_maps_slides(template_path, old_deck_path, tmp_path):
    from plans import SECTION_LAYOUT, fixture_plans
    from autoslide.build import build_deck
    from autoslide.extract import extract_deck
    out = tmp_path / "o.pptx"
    res = build_deck(template_path, extract_deck(old_deck_path), fixture_plans(), out,
                     section_layout=SECTION_LAYOUT)
    src = res.output_sources()
    assert len(src) == len(Presentation(out).slides)
    assert src[0] == 1 and src.count(None) == len(res.section_slides)
    assert src.count(3) >= 2


def test_pipeline_rebuilds_overflowing_slides_tighter(monkeypatch, template_path, old_deck_path, tmp_path):
    from autoslide import pipeline
    from autoslide.ai.fake import FakeLLM
    calls = []
    real_build = pipeline.build_deck

    def spy_build(*a, **k):
        calls.append(set(k.get("tight", set())))
        return real_build(*a, **k)

    results = iter([[3], []])  # lần render đầu: slide ra số 3 tràn; lần sau hết tràn
    monkeypatch.setattr(pipeline, "build_deck", spy_build)
    monkeypatch.setattr(pipeline, "find_soffice", lambda: "soffice")
    monkeypatch.setattr(pipeline, "to_pdf", lambda pptx, d: pptx)
    monkeypatch.setattr(pipeline, "pdf_to_pngs", lambda pdf, d: [])
    monkeypatch.setattr(pipeline, "find_overflows", lambda pptx, pdf: next(results))
    res = pipeline.restyle(old_deck_path, template_path, tmp_path / "out", FakeLLM([]),
                           pipeline.Options(add_images=False, cache_dir=None))
    assert len(calls) == 2 and calls[0] == set() and calls[1]
    assert not any("tràn" in m for _, m in res.report.flagged)


def test_pipeline_flags_overflow_that_remains(monkeypatch, template_path, old_deck_path, tmp_path):
    from autoslide import pipeline
    from autoslide.ai.fake import FakeLLM
    monkeypatch.setattr(pipeline, "find_soffice", lambda: "soffice")
    monkeypatch.setattr(pipeline, "to_pdf", lambda pptx, d: pptx)
    monkeypatch.setattr(pipeline, "pdf_to_pngs", lambda pdf, d: [])
    monkeypatch.setattr(pipeline, "find_overflows", lambda pptx, pdf: [3])
    res = pipeline.restyle(old_deck_path, template_path, tmp_path / "out", FakeLLM([]),
                           pipeline.Options(add_images=False, cache_dir=None))
    assert any("tràn" in m for _, m in res.report.flagged)

import pytest
from pptx import Presentation

from plans import SECTION_LAYOUT, fixture_plans
from autoslide import render
from autoslide.build import build_deck
from autoslide.extract import extract_deck
from autoslide.render import RenderError, find_soffice, pdf_to_pngs, to_pdf


@pytest.mark.skipif(find_soffice() is None, reason="Chưa cài LibreOffice")
def test_render_roundtrip(template_path, old_deck_path, tmp_path):
    out = tmp_path / "out.pptx"
    build_deck(template_path, extract_deck(old_deck_path), fixture_plans(), out, section_layout=SECTION_LAYOUT)
    pdf = to_pdf(out, tmp_path)
    import pypdfium2
    n = len(pypdfium2.PdfDocument(str(pdf)))
    assert n == len(Presentation(out).slides)
    assert len(pdf_to_pngs(pdf, tmp_path / "png")) == n


def test_missing_soffice_raises_vietnamese(monkeypatch, tmp_path):
    monkeypatch.setattr(render, "find_soffice", lambda: None)
    with pytest.raises(RenderError, match="Chưa cài LibreOffice"):
        to_pdf(tmp_path / "x.pptx", tmp_path)


def test_find_soffice_env(monkeypatch, tmp_path):
    fake = tmp_path / "soffice.exe"
    fake.write_text("")
    monkeypatch.setenv("AUTOSLIDE_SOFFICE", str(fake))
    assert find_soffice() == str(fake)


def test_pdf_to_pngs_names(tmp_path):
    import pypdfium2
    pdf = pypdfium2.PdfDocument.new()
    pdf.new_page(400, 300)
    pdf.new_page(400, 300)
    path = tmp_path / "t.pdf"
    pdf.save(str(path))
    pngs = pdf_to_pngs(path, tmp_path / "png", width_px=200)
    assert [p.name for p in pngs] == ["slide-01.png", "slide-02.png"]

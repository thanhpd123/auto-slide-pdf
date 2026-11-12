"""Phép đo chữ phải khớp với bản render thật: không tràn, và không chia khi còn nhiều chỗ."""
import pytest
from pptx import Presentation
from pptx.oxml.ns import qn
from lxml import etree

from fixtures_builder import make_template
from autoslide.fit import fits, measure_height, INSET
from autoslide.model import Paragraph, PlaceholderInfo, Run
from autoslide.render import find_soffice
from autoslide.template import read_layouts


def _set_body_spacing(path, line_pct=150, before_pt=12):
    prs = Presentation(path)
    lvl1 = prs.slide_master._element.find(".//" + qn("p:bodyStyle")).find(qn("a:lvl1pPr"))
    for tag in ("a:lnSpc", "a:spcBef", "a:spcAft"):
        for el in lvl1.findall(qn(tag)):
            lvl1.remove(el)
    ln = etree.SubElement(lvl1, qn("a:lnSpc"))
    etree.SubElement(ln, qn("a:spcPct"), val=str(line_pct * 1000))
    sb = etree.SubElement(lvl1, qn("a:spcBef"))
    etree.SubElement(sb, qn("a:spcPts"), val=str(before_pt * 100))
    # thứ tự phần tử con của lvl1pPr: lnSpc, spcBef, spcAft trước defRPr
    for el in (ln, sb):
        lvl1.remove(el)
    lvl1.insert(0, sb)
    lvl1.insert(0, ln)
    prs.save(path)


def test_template_reads_spacing_and_font(tmp_path):
    tpl = make_template(tmp_path / "t.pptx")
    _set_body_spacing(tpl)
    body = next(p for p in read_layouts(tpl)[1].placeholders if p.kind == "body")
    assert body.line_spacing == pytest.approx(1.5)
    assert body.para_space_pt == pytest.approx(12)
    assert body.font_name == "Calibri"


def test_measure_uses_line_spacing():
    paras = [Paragraph([Run("word " * 30)]) for _ in range(3)]
    base = measure_height(paras, 5_000_000, 18)
    loose = measure_height(paras, 5_000_000, 18, line_spacing=1.5)
    assert loose > base * 1.3


WORDS = "lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor".split()


@pytest.mark.skipif(find_soffice() is None, reason="Chưa cài LibreOffice")
def test_fit_matches_render(tmp_path):
    import pypdfium2
    from autoslide.build import write_paragraphs
    from autoslide.render import to_pdf
    from autoslide.template import blank_from_template
    tpl = make_template(tmp_path / "t.pptx")
    body = next(p for p in read_layouts(tpl)[1].placeholders if p.kind == "body")
    cases = []
    for n_par in range(1, 16, 2):
        for n_words in (4, 14):
            cases.append([Paragraph([Run(" ".join(WORDS[(i + k) % len(WORDS)] for k in range(n_words)))])
                          for i in range(n_par)])
    prs = blank_from_template(tpl)
    for paras in cases:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        for ph in list(s.placeholders):
            if ph.placeholder_format.idx == body.idx:
                write_paragraphs(ph.text_frame, paras)
            else:
                ph._element.getparent().remove(ph._element)
    out = tmp_path / "c.pptx"
    prs.save(out)
    pdf = pypdfium2.PdfDocument(str(to_pdf(out, tmp_path)))
    top_pt, h_pt = body.top / 12700, body.height / 12700
    for paras, page in zip(cases, pdf):
        tp = page.get_textpage()
        boxes = [tp.get_charbox(c) for c in range(tp.count_chars())]
        boxes = [b for b in boxes if b[3] > b[1]]
        bottom_used = page.get_height() - min(b[1] for b in boxes)  # đáy chữ, tính từ mép trên trang
        overflow = bottom_used > top_pt + h_pt + 1
        used = bottom_used - top_pt
        n = len(paras)
        if fits(paras, body):
            assert not overflow, f"{n} đoạn: báo vừa nhưng render bị tràn"
        if used < 0.8 * h_pt:
            assert fits(paras, body), f"{n} đoạn: còn {h_pt - used:.0f}pt mà vẫn báo tràn"

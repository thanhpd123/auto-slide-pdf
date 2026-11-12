from pptx.util import Inches

from autoslide.fit import fits, measure_height, split_to_fit
from autoslide.model import Paragraph, PlaceholderInfo, Run


def P(text, level=0):
    return Paragraph(runs=[Run(text)], level=level)


def box(w=6, h=4, pt=18):
    return PlaceholderInfo(idx=1, kind="body", left=0, top=0,
                           width=Inches(w), height=Inches(h), font_pt=pt)


def joined(paras):
    return "".join(p.text for p in paras)


def test_short_text_fits():
    assert fits([P("One"), P("Two"), P("Three")], box())


def test_long_text_does_not_fit():
    assert not fits([P("x" * 10 + " word" * 22) for _ in range(14)], box())


def test_split_keeps_all_text_in_order():
    paras = [P(f"Bullet {i} " + "lorem ipsum dolor " * 6) for i in range(14)]
    pages, flag = split_to_fit(paras, box())
    assert len(pages) >= 2
    assert joined([p for page in pages for p in page]) == joined(paras)
    assert all(fits(page, box()) for page in pages)
    assert flag is False


def test_split_long_paragraph_by_sentence():
    one = P(" ".join(f"Sentence number {i} has several words in it." for i in range(30)))
    pages, flag = split_to_fit([one], box())
    assert len(pages) >= 2
    assert joined([p for page in pages for p in page]) == one.text
    assert flag is False
    monster = P("y" * 3000)
    pages, flag = split_to_fit([one, monster], box())
    assert flag is True
    assert joined([p for page in pages for p in page]) == one.text + monster.text


def test_wider_box_needs_less_height():
    paras = [P("lorem ipsum dolor sit amet " * 8)]
    assert measure_height(paras, Inches(10), 18) < measure_height(paras, Inches(4), 18)


def test_split_preserves_runs_formatting():
    p = Paragraph(runs=[Run("Bold start. ", bold=True), Run("Plain tail. " * 80)])
    pages, _ = split_to_fit([p], box())
    first = pages[0][0]
    assert first.runs[0].bold is True and first.runs[0].text == "Bold start. "

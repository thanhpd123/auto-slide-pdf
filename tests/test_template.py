import zipfile

import pytest
from pptx import Presentation

from fixtures_builder import make_template
from autoslide.template import TemplateError, blank_from_template, read_layouts


def test_read_layouts_kinds(template_path):
    layouts = read_layouts(template_path)
    tc = next(l for l in layouts if l.name == "Title and Content")
    kinds = sorted(p.kind for p in tc.placeholders)
    assert kinds == ["body", "title"]


def test_font_pt_resolved(template_path):
    for l in read_layouts(template_path):
        for p in l.placeholders:
            assert p.font_pt > 0


def test_blank_from_template_has_no_slides(tmp_path):
    tpl = make_template(tmp_path / "t.pptx", sample_slides=2)
    prs = blank_from_template(tpl)
    out = tmp_path / "blank.pptx"
    prs.save(out)
    assert len(Presentation(out).slides) == 0
    names = zipfile.ZipFile(out).namelist()
    assert not [n for n in names if n.startswith("ppt/slides/slide")]


def test_template_without_body_raises(tmp_path):
    tpl = make_template(tmp_path / "t.pptx")
    prs = Presentation(tpl)
    from pptx.enum.shapes import PP_PLACEHOLDER
    body_types = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE}
    for layout in prs.slide_layouts:
        for ph in list(layout.placeholders):
            if ph.placeholder_format.type in body_types:
                ph._element.getparent().remove(ph._element)
    prs.save(tpl)
    with pytest.raises(TemplateError):
        read_layouts(tpl)

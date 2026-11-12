from autoslide.extract import block_text, extract_deck


def test_extract_counts_and_ids(old_deck_path):
    slides = extract_deck(old_deck_path)
    assert len(slides) == 7
    s2 = slides[1]
    assert all(b.id.startswith("s2b") for b in s2.blocks)
    keys = [(b.top, b.left) for b in s2.blocks]
    assert keys == sorted(keys)


def test_extract_keeps_levels_and_runs(old_deck_path):
    s2 = extract_deck(old_deck_path)[1]
    paras = [p for b in s2.blocks for p in b.paragraphs]
    assert any(p.level == 1 for p in paras)
    runs = [r for p in paras for r in p.runs]
    assert any(r.bold is True for r in runs)
    assert any(r.baseline == 30000 for r in runs)


def test_extract_kinds(old_deck_path):
    slides = extract_deck(old_deck_path)
    tables = [b for b in slides[3].blocks if b.kind == "table"]
    assert len(tables) == 1 and "Group" in block_text(tables[0])
    pics = [b for b in slides[4].blocks if b.kind == "picture"]
    assert pics and pics[0].image_ext == "png" and pics[0].image_blob
    groups = [b for b in slides[5].blocks if b.kind == "group"]
    assert groups and "40%" in block_text(groups[0])
    assert groups[0].shape_xml


def test_extract_notes(old_deck_path):
    assert extract_deck(old_deck_path)[0].notes[0].text == "Notes 1"


def test_reading_order_groups_rows(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    for left, top, text in [(5, 2.00, "second"), (1, 2.04, "first"), (9, 1.98, "third"), (1, 4, "next row")]:
        s.shapes.add_textbox(Inches(left), Inches(top), Inches(2), Inches(1)).text_frame.text = text
    path = tmp_path / "rows.pptx"
    prs.save(path)
    order = [block_text(b) for b in extract_deck(path)[0].blocks]
    assert order == ["first", "second", "third", "next row"]


def _deck_with_break_and_field(tmp_path):
    from pptx import Presentation
    from pptx.oxml.ns import qn
    from pptx.util import Inches
    from lxml import etree
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tf = s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(2)).text_frame
    p = tf.paragraphs[0]
    p.add_run().text = "Line one"
    p.add_line_break()
    p.add_run().text = "Line two"
    p2 = tf.add_paragraph()
    p2.add_run().text = "Page "
    fld = etree.SubElement(p2._p, qn("a:fld"), id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}", type="slidenum")
    etree.SubElement(fld, qn("a:t")).text = "7"
    path = tmp_path / "br.pptx"
    prs.save(path)
    return path


def test_extract_keeps_line_breaks_and_fields(tmp_path):
    from autoslide.verify import normalize
    paras = extract_deck(_deck_with_break_and_field(tmp_path))[0].blocks[0].paragraphs
    assert normalize(paras[0].text) == "Line one Line two"
    assert "\v" in paras[0].text
    assert paras[1].text == "Page 7"

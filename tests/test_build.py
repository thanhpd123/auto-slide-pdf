import hashlib

from pptx import Presentation

from plans import SECTION_LAYOUT, fixture_plans
from autoslide.build import build_deck
from autoslide.extract import block_text, extract_deck
from autoslide.verify import normalize, verify_text

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _build(template_path, old_deck_path, tmp_path, **kw):
    out = tmp_path / "out.pptx"
    res = build_deck(template_path, extract_deck(old_deck_path), fixture_plans(), out,
                     section_layout=kw.pop("section_layout", SECTION_LAYOUT), **kw)
    return out, res


def _titles(path):
    return [s.shapes.title.text if s.shapes.title is not None else "" for s in Presentation(path).slides]


def test_build_text_roundtrip(template_path, old_deck_path, tmp_path):
    out, res = _build(template_path, old_deck_path, tmp_path)
    check = verify_text(old_deck_path, out, dropped=res.dropped_texts,
                        allowed_suffixes=(" (tiếp)",), split_pieces=res.split_pieces)
    slides = extract_deck(old_deck_path)
    media_text = {normalize(p.text) for s in slides for b in s.blocks
                  if b.kind != "text" for p in b.paragraphs}
    assert set(check.missing) <= media_text, check.missing
    assert check.extra == []
    assert "CONF 2026 · 2" in res.dropped_texts


def test_build_keeps_runs_and_levels(template_path, old_deck_path, tmp_path):
    out, _ = _build(template_path, old_deck_path, tmp_path)
    xml = b"".join(s._element.xml.encode() for s in Presentation(out).slides)
    assert b'b="1"' in xml and b'baseline="30000"' in xml and b'lvl="1"' in xml
    assert b"normAutofit" not in xml and b"spAutoFit" not in xml


def test_build_splits_long_slide(template_path, old_deck_path, tmp_path):
    out, res = _build(template_path, old_deck_path, tmp_path)
    parts = [b for b in res.slides if b.source_no == 3]
    assert len(parts) >= 2
    titles = _titles(out)
    assert sum(t == "A very dense slide (tiếp)" for t in titles) == len(parts) - 1
    prs = Presentation(out)
    idx = titles.index("A very dense slide")
    assert prs.slides[idx].notes_slide.notes_text_frame.text == "Notes 3"
    assert prs.slides[idx + 1].notes_slide.notes_text_frame.text == ""


def test_build_inserts_section_slides(template_path, old_deck_path, tmp_path):
    out, res = _build(template_path, old_deck_path, tmp_path)
    titles = _titles(out)
    i1, i2 = titles.index("01 · INTRO"), titles.index("02 · METHODS")
    assert titles[i1 + 1] == "Why this matters"
    assert titles[i2 + 1] == "Study table"
    assert titles.count("01 · INTRO") == 1
    assert len(res.section_slides) == 2


def test_build_removes_unused_placeholders(template_path, old_deck_path, tmp_path):
    out, _ = _build(template_path, old_deck_path, tmp_path)
    for s in Presentation(out).slides:
        for ph in s.placeholders:
            has_pic = ph._element.find(".//" + A + "blip") is not None
            assert has_pic or (ph.has_text_frame and ph.text_frame.text.strip()), ph.name


def test_build_flags_media_without_placer(template_path, old_deck_path, tmp_path):
    _, res = _build(template_path, old_deck_path, tmp_path)
    assert {n for n, _ in res.flagged} >= {4, 5, 6}


def test_build_does_not_modify_inputs(template_path, old_deck_path, tmp_path):
    h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    before = (h(template_path), h(old_deck_path))
    _build(template_path, old_deck_path, tmp_path)
    assert (h(template_path), h(old_deck_path)) == before


def test_build_keeps_line_break(template_path, tmp_path):
    from test_extract import _deck_with_break_and_field
    from autoslide.analyze import fallback_plan
    from autoslide.template import read_layouts
    deck = _deck_with_break_and_field(tmp_path)
    slides = extract_deck(deck)
    out = tmp_path / "o.pptx"
    res = build_deck(template_path, slides, [fallback_plan(slides[0], read_layouts(template_path))], out)
    assert b"<a:br" in Presentation(out).slides[0]._element.xml.encode()
    assert verify_text(deck, out, dropped=res.dropped_texts, allowed_suffixes=(),
                       split_pieces=res.split_pieces).ok

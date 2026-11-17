from fixtures_builder import make_template
from plans import fixture_plans
from autoslide.ai.base import LLMError
from autoslide.ai.fake import FakeLLM
from autoslide.analyze import (fallback_plan, pick_section_layout, plan_slide,
                               validate_plan)
from autoslide.extract import extract_deck
from autoslide.model import BlockRole, Placement, SlidePlan
from autoslide.template import read_layouts


def _ctx(template_path, old_deck_path):
    return extract_deck(old_deck_path), read_layouts(template_path)


def test_plan_slide_falls_back_after_retries(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    llm = FakeLLM([LLMError("x"), {"nonsense": 1}, LLMError("y")])
    plan, used_fallback = plan_slide(llm, slides[1], layouts)
    assert used_fallback is True
    assert validate_plan(plan, slides[1], layouts) == []


def test_ai_cannot_drop_content_as_footer(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    plan = fixture_plans()[1].model_copy(deep=True)
    plan.roles = [r if r.block_id != "s2b3" else BlockRole(block_id="s2b3", role="footer")
                  for r in plan.roles]
    plan.placements = [p for p in plan.placements if p.block_id != "s2b3"]
    assert validate_plan(plan, slides[1], layouts)


def test_unplaced_body_is_error(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    plan = fixture_plans()[1].model_copy(deep=True)
    plan.placements = [p for p in plan.placements if p.block_id != "s2b3"]
    assert validate_plan(plan, slides[1], layouts)


def test_media_into_text_placeholder_is_error(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    plan = fixture_plans()[3].model_copy(deep=True)
    plan.placements = [Placement(block_id=p.block_id, placeholder_idx=1 if p.block_id == "s4b3" else p.placeholder_idx)
                       for p in plan.placements]
    assert validate_plan(plan, slides[3], layouts)


def test_fixture_plans_are_valid(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    for s, p in zip(slides, fixture_plans()):
        assert validate_plan(p, s, layouts) == [], s.no


def test_fallback_plan_ignores_layout_names(tmp_path, old_deck_path):
    names = [f"Bố cục {i}" for i in range(10)] + ["Google Shape;12"]
    tpl = make_template(tmp_path / "weird.pptx", layout_names=names)
    slides, layouts = extract_deck(old_deck_path), read_layouts(tpl)
    for s in slides:
        plan = fallback_plan(s, layouts)
        assert validate_plan(plan, s, layouts) == [], (s.no, validate_plan(plan, s, layouts))
    p2 = fallback_plan(slides[1], layouts)
    roles = {r.block_id: r.role for r in p2.roles}
    assert roles["s2b1"] == "section_label" and roles["s2b2"] == "title"
    assert roles["s2b4"] == "citation" and roles["s2b5"] == "footer"
    p5 = fallback_plan(slides[4], layouts)
    assert any(ph.kind == "picture" for ph in layouts[p5.layout_index].placeholders)


def test_pick_section_layout(template_path):
    layouts = read_layouts(template_path)
    assert layouts[pick_section_layout(layouts)].name == "Section Header"


def _text_block(bid, text, top, font=18, left=0):
    from autoslide.model import Block, Paragraph, Run
    return Block(id=bid, kind="text", paragraphs=[Paragraph([Run(text)])], left=left, top=top,
                 width=2000000, height=400000, font_pt=font)


def test_big_number_is_stat_not_section_label():
    from autoslide.analyze import _guess_roles
    from autoslide.model import SourceSlide
    blocks = [_text_block("s4b1", "03 · RESULTS", 100000, 12),
              _text_block("s4b2", "Main finding", 600000, 32),
              _text_block("s4b3", "45.6%", 2000000, 44),
              _text_block("s4b4", "3. Methods overview", 3000000, 12)]
    roles = _guess_roles(SourceSlide(no=4, blocks=blocks, notes=[], width=12192000, height=6858000))
    assert roles["s4b1"] == "section_label"
    assert roles["s4b3"] == "stat"
    assert roles["s4b4"] == "body"  # giữa slide → không phải nhãn chương


def test_numbered_items_are_not_section_labels():
    from autoslide.analyze import _guess_roles
    from autoslide.model import SourceSlide
    blocks = [_text_block("s5b1", "Treatment steps", 300000, 32),
              _text_block("s5b2", "1. Diagnosis", 1500000, 18),
              _text_block("s5b3", "2. Treatment", 2500000, 18),
              _text_block("s5b4", "3. Follow up", 3500000, 18)]
    roles = _guess_roles(SourceSlide(no=5, blocks=blocks, notes=[], width=12192000, height=6858000))
    assert [roles[b] for b in ("s5b2", "s5b3", "s5b4")] == ["body", "body", "body"]
    assert roles["s5b1"] == "title"


def test_two_top_labels_are_not_section_labels():
    from autoslide.analyze import _guess_roles
    from autoslide.model import SourceSlide
    blocks = [_text_block("s6b1", "01 · ONE", 100000, 12, left=0),
              _text_block("s6b2", "02 · TWO", 100000, 12, left=5000000),
              _text_block("s6b3", "Heading", 700000, 32)]
    roles = _guess_roles(SourceSlide(no=6, blocks=blocks, notes=[], width=12192000, height=6858000))
    assert roles["s6b1"] == roles["s6b2"] == "body"


def test_numbered_reference_is_citation_not_section_label():
    from autoslide.analyze import _guess_roles
    from autoslide.model import SourceSlide
    blocks = [_text_block("s9b1", "Key references", 600000, 32),
              _text_block("s9b2", "1. Smith J, Doe A et al. J Test 2020;12:34-56", 2000000, 12)]
    roles = _guess_roles(SourceSlide(no=9, blocks=blocks, notes=[], width=12192000, height=6858000))
    assert roles["s9b2"] == "citation"


def test_footer_with_zero_padded_slide_number():
    from autoslide.analyze import _guess_roles
    from autoslide.model import SourceSlide
    blocks = [_text_block("s9b1", "Heading", 600000, 32),
              _text_block("s9b2", "Body line", 2000000, 18),
              _text_block("s9b3", "CONF 2030 · 09", 6500000, 10)]
    roles = _guess_roles(SourceSlide(no=9, blocks=blocks, notes=[], width=12192000, height=6858000))
    assert roles["s9b3"] == "footer"


def test_big_number_with_unit_letter_is_stat_not_title():
    from autoslide.analyze import _guess_roles
    from autoslide.model import SourceSlide
    blocks = [_text_block("s5b1", "Real heading here", 600000, 28),
              _text_block("s5b2", "123 M", 1500000, 48),
              _text_block("s5b3", "people affected worldwide", 2300000, 16)]
    roles = _guess_roles(SourceSlide(no=5, blocks=blocks, notes=[], width=12192000, height=6858000))
    assert roles["s5b2"] == "stat" and roles["s5b1"] == "title"


def test_split_after_title_is_rejected(template_path, old_deck_path):
    # chia ngay sau tiêu đề thì slide đầu chỉ còn tiêu đề, không có nội dung
    slides, layouts = _ctx(template_path, old_deck_path)
    dense = slides[2]
    plan = fallback_plan(dense, layouts)
    title = next(r.block_id for r in plan.roles if r.role == "title")
    plan = plan.model_copy(update={"split_after_block_id": title})
    assert any("split" in e for e in validate_plan(plan, dense, layouts))


def test_split_after_last_block_is_rejected(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    dense = slides[2]
    plan = fallback_plan(dense, layouts)
    last = plan.placements[-1].block_id
    plan = plan.model_copy(update={"split_after_block_id": last})
    assert any("split" in e for e in validate_plan(plan, dense, layouts))


def test_options_never_put_body_into_small_font_box(template_path, old_deck_path):
    # ô chú thích chữ nhỏ không được dùng để nhét thân bài cho ít slide (= thu nhỏ chữ)
    from autoslide.analyze import candidates
    slides, layouts = _ctx(template_path, old_deck_path)
    dense = slides[2]
    for plan in candidates(dense, layouts):
        layout = layouts[plan.layout_index]
        phs = {p.idx: p for p in layout.placeholders}
        biggest = max(p.font_pt for p in layout.placeholders if p.kind == "body")
        roles = {r.block_id: r.role for r in plan.roles}
        for pl in plan.placements:
            ph = phs.get(pl.placeholder_idx)
            if roles[pl.block_id] == "body" and ph is not None and ph.kind == "body":
                assert ph.font_pt >= 0.8 * biggest, (layout.name, pl)

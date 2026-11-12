"""Code dựng sẵn phương án, AI chỉ chọn và sửa vai trò."""
from pptx import Presentation
from pptx.util import Inches

from fixtures_builder import _box
from autoslide.ai.base import LLMError
from autoslide.ai.fake import FakeLLM
from autoslide.analyze import PlanChoice, candidates, fallback_plan, plan_slide, validate_plan
from autoslide.extract import extract_deck
from autoslide.model import BlockRole
from autoslide.template import read_layouts


def _ctx(template_path, old_deck_path):
    return extract_deck(old_deck_path), read_layouts(template_path)


def test_candidates_valid_distinct_and_few(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    for s in slides:
        cands = candidates(s, layouts)
        assert 1 <= len(cands) <= 3
        assert len({c.layout_index for c in cands}) == len(cands)
        for c in cands:
            assert validate_plan(c, s, layouts) == [], (s.no, validate_plan(c, s, layouts))


def test_plan_slide_applies_choice(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    cands = candidates(slides[1], layouts)
    assert len(cands) >= 2
    llm = FakeLLM([PlanChoice(option=2)])
    plan, used_fallback = plan_slide(llm, slides[1], layouts)
    assert used_fallback is False and plan.layout_index == cands[1].layout_index


def test_plan_slide_applies_role_fix(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    llm = FakeLLM([PlanChoice(option=1, role_fixes=[BlockRole(block_id="s2b4", role="body")])])
    plan, _ = plan_slide(llm, slides[1], layouts)
    roles = {r.block_id: r.role for r in plan.roles}
    assert roles["s2b4"] == "body"
    main = {p.block_id: p.placeholder_idx for p in plan.placements}
    assert main["s2b4"] == main["s2b3"]


def test_plan_slide_rejects_content_dropped_as_footer(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    bad = PlanChoice(option=1, role_fixes=[BlockRole(block_id="s2b3", role="footer")])
    llm = FakeLLM([bad, bad, bad])
    plan, used_fallback = plan_slide(llm, slides[1], layouts)
    assert used_fallback is True and "s2b3" in llm.calls[1][1]
    assert {r.block_id: r.role for r in plan.roles}["s2b3"] != "footer"


def test_plan_slide_out_of_range_then_ok(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    llm = FakeLLM([PlanChoice(option=9), LLMError("x"), PlanChoice(option=1, image_query="lung")])
    plan, used_fallback = plan_slide(llm, slides[1], layouts)
    assert used_fallback is False and plan.image_query == "lung"


def test_prompt_is_short(template_path, old_deck_path):
    slides, layouts = _ctx(template_path, old_deck_path)
    llm = FakeLLM([PlanChoice(option=1)])
    plan_slide(llm, slides[2], layouts)
    assert len(llm.calls[0][1]) < 2500


def _card_deck(tmp_path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.4, 10, 0.9, ["Four cards"], size=32)
    for col, x in enumerate((0.5, 6.8)):
        for row, y in enumerate((1.8, 4.2)):
            _box(s, x, y, 5.5, 0.5, [f"Card {col}{row} heading"], size=20)
            _box(s, x, y + 0.6, 5.5, 1.2, [f"Card {col}{row} detail text that is a bit longer"], size=14)
    path = tmp_path / "cards.pptx"
    prs.save(path)
    return path


def test_card_slide_uses_side_by_side_layout(template_path, tmp_path):
    slides = extract_deck(_card_deck(tmp_path))
    layouts = read_layouts(template_path)
    plan = fallback_plan(slides[0], layouts)
    layout = layouts[plan.layout_index]
    bodies = sorted((p for p in layout.placeholders if p.kind == "body"), key=lambda p: p.left)
    assert len(bodies) >= 2 and bodies[0].left + bodies[0].width <= bodies[-1].left
    where = {p.block_id: p.placeholder_idx for p in plan.placements}
    text = {b.id: b.paragraphs[0].text for b in slides[0].blocks}
    left_ids = {where[i] for i, t in text.items() if t.startswith("Card 0")}
    right_ids = {where[i] for i, t in text.items() if t.startswith("Card 1")}
    assert left_ids and right_ids and not (left_ids & right_ids)
    assert validate_plan(plan, slides[0], layouts) == []

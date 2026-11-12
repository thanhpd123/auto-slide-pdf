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


def test_options_ranked_by_fewest_pages(template_path, old_deck_path):
    from autoslide.analyze import estimated_pages
    slides, layouts = _ctx(template_path, old_deck_path)
    for s in slides:
        cands = candidates(s, layouts)
        scores = [estimated_pages(c, s, layouts) for c in cands]
        assert scores[0] == min(scores), (s.no, scores)


def _long_head_card_deck(tmp_path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.4, 10, 0.9, ["Two long columns"], size=32)
    for x in (0.5, 6.8):
        for k, y in enumerate((1.8, 3.4, 5.0)):
            text = "Heading text that is fairly long but under sixty" if k == 0 else " ".join(["longword"] * 18) + f" {k}"
            _box(s, x, y, 5.5, 1.2, [text], size=14)
    path = tmp_path / "longcards.pptx"
    prs.save(path)
    return path


def test_card_head_placeholder_only_when_it_fits(template_path, tmp_path):
    from autoslide.analyze import _column_layouts, _guess_roles, _place_cards, _card_columns
    from autoslide.fit import fits
    slides = extract_deck(_long_head_card_deck(tmp_path))
    layouts = read_layouts(template_path)
    s = slides[0]
    roles = _guess_roles(s)
    blocks = {b.id: b for b in s.blocks}
    for layout in _column_layouts(layouts):
        plan = _place_cards(s, roles, layout, _card_columns(s, roles))
        phs = {p.idx: p for p in layout.placeholders}
        for pl in plan.placements:
            ph = phs.get(pl.placeholder_idx)
            if ph is not None and ph.kind == "body" and ph is not max(
                    (p for p in layout.placeholders if p.kind == "body" and abs(p.left - ph.left) < 1e5),
                    key=lambda p: p.width * p.height):
                assert fits(blocks[pl.block_id].paragraphs, ph), (layout.name, pl.block_id)


def _multi_box_title_template(tmp_path):
    """Template mặc định, layout 0 (tiêu đề) được thêm 2 ô chữ nhỏ dưới ô phụ đề."""
    import copy
    from fixtures_builder import make_template
    tpl = make_template(tmp_path / "mt.pptx")
    prs = Presentation(tpl)
    layout = prs.slide_layouts[0]
    sub = next(ph for ph in layout.placeholders if ph.placeholder_format.idx == 1)
    sub.left, sub.top, sub.width, sub.height = Inches(1.5), Inches(4.0), Inches(9), Inches(1.0)
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    for k, top in ((10, 5.1), (11, 6.2)):
        el = copy.deepcopy(sub._element)
        el.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}ph").set("idx", str(k))
        el.find(".//" + A + "off").set("y", str(int(Inches(top))))
        layout.shapes._spTree.append(el)
    prs.save(tpl)
    return tpl


def test_title_slide_spreads_lines_over_small_boxes(tmp_path):
    from autoslide.analyze import estimated_pages
    tpl = _multi_box_title_template(tmp_path)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 1, 1.5, 10, 1.2, ["Synthetic Talk Title"], size=40)
    for y, t in ((3.5, "Presenter Name, MD"), (4.2, "Department of Testing"), (4.9, "Some City, 2030")):
        _box(s, 1, y, 8, 0.5, [t], size=16)
    deck = tmp_path / "title.pptx"
    prs.save(deck)
    slide = extract_deck(deck)[0]
    layouts = read_layouts(tpl)
    plan = fallback_plan(slide, layouts)
    assert plan.layout_index == 0
    assert estimated_pages(plan, slide, layouts) == (0, 1)


def _deck_with(tmp_path, bullets, citation, pic=True):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.4, 10, 0.9, ["Heading"], size=32)
    _box(s, 0.5, 1.6, 6, 4.5, bullets, size=16)
    if pic:
        import io
        from fixtures_builder import png_bytes
        s.shapes.add_picture(io.BytesIO(png_bytes()), Inches(7), Inches(1.6), Inches(5), Inches(3.7))
    _box(s, 0.5, 6.5, 12, 0.6, [citation], size=10)
    path = tmp_path / "d.pptx"
    prs.save(path)
    return path


LONG_CITE = ("Smith J, Doe A, Roe B, Poe C et al. A long synthetic reference used for testing. "
             "J Test Med 2021;12(3):345-367 · Moe D et al. Another synthetic paper. Test Rep 2019;4:11-19 · "
             "Zoe E et al. Third one. Synth J 2018;7:1-9")


def test_long_citation_not_forced_into_small_box(template_path, tmp_path):
    from autoslide.analyze import _guess_roles, _place
    slides = extract_deck(_deck_with(tmp_path, ["One", "Two"], LONG_CITE, pic=False))
    prs = Presentation(template_path)  # thu nhỏ ô chú thích của layout 7 thành một dòng
    cap = next(ph for ph in prs.slide_layouts[7].placeholders if ph.placeholder_format.idx == 2)
    cap.height = Inches(0.5)
    prs.save(template_path)
    layouts = read_layouts(template_path)
    s = slides[0]
    roles = _guess_roles(s)
    cite = next(b.id for b in s.blocks if roles[b.id] == "citation")
    plan = _place(s, roles, layouts[7])  # Content with Caption: ô lớn + ô chú thích nhỏ
    where = {p.block_id: p.placeholder_idx for p in plan.placements}
    assert where[cite] == -1


def test_short_citation_still_uses_small_box(template_path, tmp_path):
    from autoslide.analyze import _guess_roles, _place
    slides = extract_deck(_deck_with(tmp_path, ["One", "Two"], "Smith J. J Test 2020;1:1", pic=False))
    layouts = read_layouts(template_path)
    s = slides[0]
    roles = _guess_roles(s)
    cite = next(b.id for b in s.blocks if roles[b.id] == "citation")
    where = {p.block_id: p.placeholder_idx for p in _place(s, roles, layouts[7]).placements}
    assert where[cite] != -1


def test_continuation_slide_uses_text_only_layout(template_path, tmp_path):
    from autoslide.build import build_deck
    from autoslide.build_media import MediaPlacer
    from autoslide.model import BlockRole, Placement, SlidePlan
    bullets = [f"Bullet {i} with a reasonably long synthetic sentence for testing" for i in range(10)]
    deck = _deck_with(tmp_path, bullets, "Smith J. J Test 2020;1:1")
    s = extract_deck(deck)[0]
    kinds = {b.id: b.kind for b in s.blocks}
    ids = [b.id for b in s.blocks]
    plan = SlidePlan(layout_index=8, roles=[BlockRole(block_id=i, role="title" if i == ids[0] else
                                                      ("other" if kinds[i] == "picture" else "body")) for i in ids],
                     placements=[Placement(block_id=i, placeholder_idx=0 if i == ids[0] else
                                           (1 if kinds[i] == "picture" else 2)) for i in ids])
    out = tmp_path / "o.pptx"
    res = build_deck(template_path, [s], [plan], out, media=MediaPlacer(Presentation(deck)))
    assert len(res.slides) >= 2
    from pptx.enum.shapes import PP_PLACEHOLDER
    later = Presentation(out).slides[1]
    assert not any(ph.placeholder_format.type == PP_PLACEHOLDER.PICTURE
                   for ph in later.slide_layout.placeholders)


def _card_grid_deck(tmp_path):
    import io
    from fixtures_builder import png_bytes
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _box(s, 0.5, 0.4, 10, 0.9, ["Grades of something"], size=32)
    for k, x in enumerate((0.5, 3.6, 6.7, 9.8)):
        s.shapes.add_picture(io.BytesIO(png_bytes(200, 200)), Inches(x + 0.5), Inches(1.8), Inches(2), Inches(2))
        _box(s, x, 4.0, 3, 0.4, [f"G{k}"], size=20)
        _box(s, x, 4.5, 3, 0.4, [f"Label {k}"], size=14)
        _box(s, x, 5.0, 3, 0.6, [f"Short description {k}"], size=11)
    _box(s, 0.5, 6.6, 12, 0.4, ["Smith J et al. J Test 2020;1:2-3"], size=9)
    path = tmp_path / "grid.pptx"
    prs.save(path)
    return path


def test_card_grid_kept_as_drawing(template_path, tmp_path):
    from autoslide.build import build_deck
    from autoslide.build_media import MediaPlacer
    from autoslide.verify import verify_text
    deck = _card_grid_deck(tmp_path)
    slides = extract_deck(deck)
    layouts = read_layouts(template_path)
    plan = fallback_plan(slides[0], layouts)
    where = {p.block_id: p.placeholder_idx for p in plan.placements}
    texts = {b.id: b.paragraphs[0].text if b.paragraphs else "" for b in slides[0].blocks}
    card = [i for i, t in texts.items() if t.startswith(("Label", "Short")) or len(t) == 2 or t == ""]
    assert len(card) == 16 and all(where[i] == -2 for i in card)
    out = tmp_path / "o.pptx"
    res = build_deck(template_path, slides, [plan], out, media=MediaPlacer(Presentation(deck)))
    assert len(res.slides) == 1
    s = Presentation(out).slides[0]
    groups = [sh for sh in s.shapes if sh.shape_type == 6]
    assert len(groups) == 1
    pics = [sh for sh in groups[0].shapes if sh.shape_type == 13]
    assert len(pics) == 4
    assert verify_text(deck, out, dropped=res.dropped_texts, allowed_suffixes=(),
                       split_pieces=res.split_pieces).ok
    assert any("giữ nguyên" in m.lower() for _, m in res.flagged)

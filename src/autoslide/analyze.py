"""Lập kế hoạch cho từng slide: AI đề xuất, code kiểm tra, sai thì dùng luật dự phòng."""
from __future__ import annotations

import re

from pydantic import ValidationError

from .ai.base import LLM, LLMError
from .extract import block_text
from .model import Block, BlockRole, LayoutInfo, Placement, PlaceholderInfo, SlidePlan, SourceSlide
from .prompts import PLAN_SYSTEM, plan_user

MEDIA = ("picture", "table", "group", "chart", "other")
_LABEL = re.compile(r"^\d{1,2}\s*(?:[·\-–]|\.(?=\s))\s*[^\d\s]")
_STAT = re.compile(r"^[<>≈~]?\s*\d[\d.,]*\s*(%|x|×)?$")
_CITATION_YEAR = re.compile(r"(19|20)\d\d")
_CITATION_MARK = re.compile(r";|:|et al", re.I)


def slide_payload(slide: SourceSlide) -> dict:
    W, H = slide.width or 1, slide.height or 1
    return {"slide_no": slide.no, "blocks": [
        {"id": b.id, "kind": b.kind,
         "box_pct": [round(100 * b.left / W), round(100 * b.top / H),
                     round(100 * b.width / W), round(100 * b.height / H)],
         "font_pt": b.font_pt, "text": block_text(b)[:200]}
        for b in slide.blocks]}


def is_footer_candidate(block: Block, slide: SourceSlide) -> bool:
    """Footer chỉ là một dòng ngắn, có số trang ở đầu/cuối, nằm sát mép trên/dưới slide."""
    text = block_text(block).strip()
    if block.kind != "text" or len(block.paragraphs) != 1 or len(text) > 60:
        return False
    no = slide.no
    if not re.search(rf"(^{no}(?!\d))|((?<!\d){no}$)", text):
        return False
    h = slide.height or 1
    return block.top + block.height >= 0.85 * h or block.top <= 0.10 * h


def validate_plan(plan: SlidePlan, slide: SourceSlide, layouts: list[LayoutInfo]) -> list[str]:
    errs: list[str] = []
    blocks = {b.id: b for b in slide.blocks}
    if not 0 <= plan.layout_index < len(layouts):
        return [f"layout_index {plan.layout_index} does not exist"]
    phs = {p.idx: p for p in layouts[plan.layout_index].placeholders}
    roles = {r.block_id: r.role for r in plan.roles}
    for bid in sorted(set(roles) | {p.block_id for p in plan.placements}):
        if bid not in blocks:
            errs.append(f"unknown block_id {bid}")
    for bid, role in roles.items():
        if role == "footer" and bid in blocks and not is_footer_candidate(blocks[bid], slide):
            errs.append(f"{bid} is not a footer (footer = short text containing the slide number)")
    counts: dict[str, int] = {}
    for pl in plan.placements:
        counts[pl.block_id] = counts.get(pl.block_id, 0) + 1
        b = blocks.get(pl.block_id)
        if b is None:
            continue
        if pl.placeholder_idx != -1 and pl.placeholder_idx not in phs:
            errs.append(f"placeholder_idx {pl.placeholder_idx} not in layout {plan.layout_index}")
            continue
        kind = phs[pl.placeholder_idx].kind if pl.placeholder_idx != -1 else None
        if b.kind in MEDIA and kind in ("title", "body"):
            errs.append(f"{b.id} is a {b.kind}; it cannot go into a {kind} placeholder")
        if b.kind == "text" and kind in ("picture", "table", "chart"):
            errs.append(f"{b.id} is text; it cannot go into a {kind} placeholder")
    for bid in blocks:
        role = roles.get(bid, "body")
        n = counts.get(bid, 0)
        if role in ("footer", "section_label"):
            if n > 1:
                errs.append(f"{bid} placed more than once")
        elif n != 1:
            errs.append(f"{bid} must be placed exactly once (placed {n} times)")
    if plan.split_after_block_id and plan.split_after_block_id not in counts:
        errs.append(f"split_after_block_id {plan.split_after_block_id} is not a placed block")
    return errs


# ---------- luật dự phòng ----------

def _area(p: PlaceholderInfo | None) -> int:
    return p.width * p.height if p else 0


def _kinds(l: LayoutInfo) -> list[str]:
    return [p.kind for p in l.placeholders]


def _best_body(l: LayoutInfo) -> PlaceholderInfo | None:
    return max((p for p in l.placeholders if p.kind == "body"), key=_area, default=None)


def _guess_roles(slide: SourceSlide) -> dict[str, str]:
    roles: dict[str, str] = {}
    for b in slide.blocks:
        t = block_text(b)
        if b.kind in MEDIA:
            roles[b.id] = "other"
        elif len(t) <= 12 and _STAT.match(t.strip()):
            roles[b.id] = "stat"
        elif is_footer_candidate(b, slide):
            roles[b.id] = "footer"
        elif _CITATION_YEAR.search(t) and _CITATION_MARK.search(t) and len(t) <= 300:
            roles[b.id] = "citation"
        elif _LABEL.match(t) and len(t) <= 60 and "\n" not in t:
            roles[b.id] = "section_label"
        else:
            roles[b.id] = "body"
    # nhãn chương: phải nằm sát mép trên, chữ không to hơn các khối khác, và chỉ có một
    labels = [b for b in slide.blocks if roles[b.id] == "section_label"]
    biggest = max((b.font_pt or 0 for b in slide.blocks if b.kind == "text"), default=0)
    ok = [b for b in labels if b.top <= 0.15 * slide.height and (b.font_pt or 0) < biggest]
    for b in labels:
        if len(ok) != 1 or b is not ok[0]:
            roles[b.id] = "body"
    cands =[b for b in slide.blocks if b.kind == "text" and roles[b.id] == "body"
             and b.top < slide.height / 2]
    if cands:
        title = max(cands, key=lambda b: (b.font_pt or 0, -b.top))
        roles[title.id] = "title"
        if slide.no == 1:
            for b in cands:
                if b.id != title.id and len(block_text(b)) <= 80:
                    roles[b.id] = "subtitle"
    return roles


def _choose_layout(slide: SourceSlide, roles: dict[str, str], layouts: list[LayoutInfo]) -> LayoutInfo:
    kinds = {b.kind for b in slide.blocks}
    has_body = any(r in ("body", "subtitle", "citation", "caption", "stat") for r in roles.values())
    titled = [l for l in layouts if "title" in _kinds(l)] or layouts
    if "picture" in kinds and has_body:
        cands = [l for l in titled if "picture" in _kinds(l) and "body" in _kinds(l)]
        if cands:
            return max(cands, key=lambda l: _area(_best_body(l)))
    if "table" in kinds:
        cands = [l for l in titled if "table" in _kinds(l)]
        if cands:
            return cands[0]
    if not has_body and not (kinds & set(MEDIA)):
        only_title = [l for l in titled if _kinds(l) == ["title"]]
        if only_title:
            return only_title[0]
    if slide.no == 1 and "title" in _kinds(layouts[0]) and "body" in _kinds(layouts[0]):
        return layouts[0]
    with_body = [l for l in titled if "body" in _kinds(l)] or [l for l in layouts if "body" in _kinds(l)]
    return max(with_body, key=lambda l: (_area(_best_body(l)), -sum(k == "body" for k in _kinds(l))))


def fallback_plan(slide: SourceSlide, layouts: list[LayoutInfo]) -> SlidePlan:
    roles = _guess_roles(slide)
    layout = _choose_layout(slide, roles, layouts)
    title_ph = next((p for p in layout.placeholders if p.kind == "title"), None)
    main = _best_body(layout)
    small = min((p for p in layout.placeholders if p.kind == "body" and p is not main),
                key=_area, default=None)
    by_kind = {k: next((p for p in layout.placeholders if p.kind == k), None)
               for k in ("picture", "table", "chart")}
    placements = []
    for b in slide.blocks:
        role = roles[b.id]
        if role in ("footer", "section_label"):
            continue
        if b.kind in MEDIA:
            ph = by_kind.get(b.kind)
            idx = ph.idx if ph else -1
        elif role == "title" and title_ph:
            idx = title_ph.idx
        elif role == "citation":
            idx = small.idx if small else -1
        else:
            idx = main.idx if main else (title_ph.idx if title_ph else -1)
        placements.append(Placement(block_id=b.id, placeholder_idx=idx))
    return SlidePlan(roles=[BlockRole(block_id=k, role=v) for k, v in roles.items()],
                     layout_index=layout.index, placements=placements)


def plan_slide(llm: LLM, slide: SourceSlide, layouts: list[LayoutInfo], *,
               retries: int = 2) -> tuple[SlidePlan, bool]:
    payload = slide_payload(slide)
    errors: list[str] | None = None
    for _ in range(retries + 1):
        try:
            plan = llm.complete_json(PLAN_SYSTEM, plan_user(payload, layouts, errors), SlidePlan)
        except (LLMError, ValidationError) as e:
            errors = [f"invalid answer: {str(e)[:300]}"]
            continue
        errors = validate_plan(plan, slide, layouts)
        if not errors:
            return plan, False
    return fallback_plan(slide, layouts), True


def pick_section_layout(layouts: list[LayoutInfo]) -> int | None:
    biggest = max((_area(p) for l in layouts for p in l.placeholders if p.kind == "body"), default=1)
    cands = [l for l in layouts
             if "title" in _kinds(l)
             and not {"picture", "table", "chart"} & set(_kinds(l))
             and 1 <= sum(k == "body" for k in _kinds(l)) <= 2
             and all(_area(p) < 0.5 * biggest for p in l.placeholders if p.kind == "body")]
    named = [l for l in cands if re.search(r"section|chương|divider|header", l.name, re.I)]
    pick = (named or cands or [None])[0]
    return pick.index if pick else None

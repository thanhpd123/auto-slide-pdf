"""Lập kế hoạch cho từng slide: AI đề xuất, code kiểm tra, sai thì dùng luật dự phòng."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Callable

from pydantic import BaseModel, ValidationError

from .ai.base import LLM, LLMError
from .extract import block_text
from .fit import fits, split_title_overflow, split_to_fit
from .model import LINE_BREAK, Block, BlockRole, LayoutInfo, Placement, PlaceholderInfo, SlidePlan, SourceSlide
from .prompts import PLAN_CHOICE_SYSTEM

if TYPE_CHECKING:
    from .cache import PlanCache

MEDIA = ("picture", "table", "group", "chart", "other")
_LABEL = re.compile(r"^\d{1,2}\s*(?:[·\-–]|\.(?=\s))\s*[^\d\s]")
# số nổi bật: "45%", "1,249", "×3", "123 M", "2.5 tỷ" (con số + đơn vị ngắn tuỳ chọn)
_STAT = re.compile(r"^[<>≈~×x]?\s*\d[\d.,]*\s*(%|x|×|[A-Za-zÀ-ỹ]{1,5})?\+?$")
_CITATION_YEAR = re.compile(r"(19|20)\d\d")
_CITATION_MARK = re.compile(r";|:|et al", re.I)
_SENTENCE_BREAK = re.compile(r"[.!?;]\s+")
_ACRONYM_LETTER = re.compile(r"^[A-ZÀ-Ỹ][.:–-]?$")


def is_acronym_letter(b: Block) -> bool:
    """Khối chỉ chứa một chữ cái in hoa lớn (thường dùng để ghép chữ viết tắt)."""
    if b.kind != "text" or len(b.paragraphs) != 1:
        return False
    return bool(_ACRONYM_LETTER.match(block_text(b).strip()))


def is_footer_candidate(block: Block, slide: SourceSlide) -> bool:
    """Footer chỉ là một dòng ngắn, có số trang ở đầu/cuối, nằm sát mép trên/dưới slide."""
    text = block_text(block).strip()
    if block.kind != "text" or len(block.paragraphs) != 1 or len(text) > 60:
        return False
    if _CITATION_YEAR.search(text) and _CITATION_MARK.search(text):
        return False  # trông như trích dẫn (năm + ; : et al) thì không bao giờ là footer
    no = slide.no
    if not re.search(rf"(^0*{no}(?!\d))|((?<!\d)0*{no}$)", text):  # chấp nhận "09" cho slide 9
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
        if pl.placeholder_idx == DRAWING:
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
    elif plan.split_after_block_id:
        order = [pl.block_id for pl in plan.placements
                 if pl.block_id in blocks and roles.get(pl.block_id) not in ("footer", "section_label")]
        cut = order.index(plan.split_after_block_id) + 1
        if not any(roles.get(b) != "title" for b in order[:cut]):
            errs.append("split_after_block_id: the first slide would hold only the title; "
                        "split after a content block")
        if not any(blocks[b].kind == "text" for b in order[cut:]):
            errs.append("split_after_block_id: nothing would be left for the second slide; use null")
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
    cands = [b for b in slide.blocks if b.kind == "text" and roles[b.id] == "body"
             and b.top < slide.height / 2 and _is_title_candidate(b)]
    if cands:
        if slide.no == 1:
            title = max(cands, key=lambda b: (b.font_pt or 0, -b.top))
        else:
            top_band = [b for b in cands if b.top <= 0.22 * slide.height]
            pool = top_band if any((b.font_pt or 0) >= 14 for b in top_band) else cands
            title = max(pool, key=_title_key)
        roles[title.id] = "title"
        if slide.no == 1:
            for b in slide.blocks:
                if (b.kind == "text" and roles[b.id] == "body"
                        and b.top < slide.height / 2 and len(block_text(b)) <= 80):
                    roles[b.id] = "subtitle"
    return roles


def _is_title_candidate(b: Block) -> bool:
    """Tiêu đề phải là khối 1 đoạn, không quá dài, không phải 1 chữ cái viết tắt và không gồm nhiều câu văn."""
    if len(b.paragraphs) != 1:
        return False
    t = block_text(b).strip()
    if not t or len(t) > 140 or _ACRONYM_LETTER.match(t):
        return False
    if len(_SENTENCE_BREAK.findall(t)) >= 2:
        return False
    return True


def _title_key(b: Block) -> tuple[bool, float, int]:
    t = block_text(b).strip()
    short_heading = len(t) <= 90 and not _SENTENCE_BREAK.search(t)
    return (short_heading, b.font_pt or 0, -b.top)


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


def _place(slide: SourceSlide, roles: dict[str, str], layout: LayoutInfo) -> SlidePlan:
    """Đặt khối vào layout theo vai trò: tiêu đề → title, trích dẫn → ô nhỏ, còn lại → ô thân bài lớn."""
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
        elif role == "citation":  # ô nhỏ chỉ khi chứa vừa; không thì đặt ở ô chữ phụ đo sẵn
            idx = small.idx if small is not None and fits(b.paragraphs, small) else -1
        else:
            idx = main.idx if main else (title_ph.idx if title_ph else -1)
        placements.append(Placement(block_id=b.id, placeholder_idx=idx))
    return SlidePlan(roles=[BlockRole(block_id=k, role=v) for k, v in roles.items()],
                     layout_index=layout.index, placements=placements)


# ---------- slide kiểu thẻ (nhiều ô xếp cột) ----------

_CARD_ROLES = ("body", "stat", "caption", "subtitle")
SMALL_FONT = 0.8  # ô có cỡ chữ < 80% ô thân bài lớn nhất = ô chú thích


def _card_columns(slide: SourceSlide, roles: dict[str, str]) -> list[list[Block]] | None:
    """Gom các khối chữ thân bài thành cột theo vị trí ngang; None nếu không giống slide thẻ."""
    cards = [b for b in slide.blocks if b.kind == "text" and roles[b.id] in _CARD_ROLES]
    if len(cards) < 3:
        return None
    cols: list[list[Block]] = []
    for b in sorted(cards, key=lambda b: b.left):
        if cols and b.left < max(x.left + x.width for x in cols[-1]) - 0.02 * slide.width:
            cols[-1].append(b)
        else:
            cols.append([b])
    if len(cols) < 2:
        return None
    # Không tách cột nếu đây là danh sách chữ viết tắt (cột chữ cái lớn cạnh cột giải thích, hoặc hàng chữ cái đơn)
    if all(len(c) == 1 and is_acronym_letter(c[0]) for c in cols):
        return None
    if len(cols) == 2 and sum(is_acronym_letter(b) for b in cols[0]) >= max(2, len(cols[0]) * 0.7):
        return None
    return [sorted(c, key=lambda b: b.top) for c in cols]


def _ph_columns(layout: LayoutInfo) -> list[list[PlaceholderInfo]]:
    cols: list[list[PlaceholderInfo]] = []
    for p in sorted((p for p in layout.placeholders if p.kind == "body"), key=lambda p: p.left):
        if cols and p.left < max(x.left + x.width for x in cols[-1]):
            cols[-1].append(p)
        else:
            cols.append([p])
    return [sorted(c, key=lambda p: p.top) for c in cols]


def _column_layouts(layouts: list[LayoutInfo]) -> list[LayoutInfo]:
    out = [l for l in layouts if "title" in _kinds(l) and len(_ph_columns(l)) >= 2
           and not {"picture", "table", "chart"} & set(_kinds(l))]
    return sorted(out, key=lambda l: (len(_ph_columns(l)) != 2, -sum(_area(p) for p in l.placeholders)))


def _place_cards(slide: SourceSlide, roles: dict[str, str], layout: LayoutInfo,
                 src_cols: list[list[Block]]) -> SlidePlan:
    """Cột nguồn → cột ô của layout (chia đều theo thứ tự trái → phải).
    Nếu cột ô có ô tiêu đề nhỏ phía trên: khối ngắn đầu tiên của nhóm vào đó, phần còn lại vào ô lớn."""
    base = _place(slide, roles, layout)
    ph_cols = _ph_columns(layout)
    n = len(ph_cols)
    where: dict[str, int] = {}
    groups: dict[int, list[Block]] = {}
    for i, col in enumerate(src_cols):
        groups.setdefault(min(n - 1, i * n // len(src_cols)), []).extend(col)
    for gi, blocks in groups.items():
        target = ph_cols[gi]
        main = max(target, key=_area)
        head = target[0] if len(target) > 1 and target[0] is not main else None
        for j, b in enumerate(blocks):
            use_head = head is not None and j == 0 and len(block_text(b)) <= 60 and fits(b.paragraphs, head)
            where[b.id] = head.idx if use_head else main.idx
    placements = [Placement(block_id=p.block_id, placeholder_idx=where.get(p.block_id, p.placeholder_idx))
                  for p in base.placements]
    return base.model_copy(update={"placements": placements})


def _place_spread(slide: SourceSlide, roles: dict[str, str], layout: LayoutInfo) -> SlidePlan:
    """Rải chữ thân bài lần lượt qua các ô của layout (trên → dưới, trái → phải): ô đầy thì sang ô sau."""
    base = _place(slide, roles, layout)
    biggest = max((p.font_pt for p in layout.placeholders if p.kind == "body"), default=0)
    # bỏ ô chữ nhỏ (ô chú thích): đổ thân bài vào đó chẳng khác gì thu nhỏ chữ
    bodies = sorted((p for p in layout.placeholders if p.kind == "body" and p.font_pt >= SMALL_FONT * biggest),
                    key=lambda p: (p.left, p.top))
    if len(bodies) < 2:
        return base
    blocks = {b.id: b for b in slide.blocks}
    movable = [pl.block_id for pl in base.placements
               if blocks[pl.block_id].kind == "text" and roles[pl.block_id] in _CARD_ROLES]
    where: dict[str, int] = {}
    k, current = 0, []
    i = 0
    while i < len(movable):
        bid = movable[i]
        # Giữ chữ cái viết tắt đi cùng khối giải thích kế tiếp trên cùng một ô
        if (i + 1 < len(movable) and is_acronym_letter(blocks[bid])
                and not is_acronym_letter(blocks[movable[i + 1]])):
            pair = [bid, movable[i + 1]]
            paras = blocks[pair[0]].paragraphs + blocks[pair[1]].paragraphs
            while k < len(bodies) - 1 and current and not fits(current + paras, bodies[k]):
                k, current = k + 1, []
            where[pair[0]] = where[pair[1]] = bodies[k].idx
            current = current + paras
            i += 2
            continue
        paras = blocks[bid].paragraphs
        while k < len(bodies) - 1 and current and not fits(current + paras, bodies[k]):
            k, current = k + 1, []
        where[bid] = bodies[k].idx
        current = current + paras
        i += 1
    placements = [Placement(block_id=p.block_id, placeholder_idx=where.get(p.block_id, p.placeholder_idx))
                  for p in base.placements]
    return base.model_copy(update={"placements": placements})


DRAWING = -2  # placeholder_idx đặc biệt: chép nguyên bố cục gốc thành một nhóm hình


def _is_diagram(slide: SourceSlide, roles: dict[str, str]) -> bool:
    """Slide sơ đồ/thẻ: nhiều nhãn ngắn xếp lưới cùng nhiều ảnh/hình — tách ra gạch đầu dòng sẽ mất nghĩa."""
    texts = [b for b in slide.blocks if b.kind == "text" and roles[b.id] in _CARD_ROLES]
    short = [b for b in texts if len(block_text(b)) <= 40]
    visuals = [b for b in slide.blocks if b.kind in ("picture", "group", "other")]
    cols = _card_columns(slide, roles) or []
    return len(short) >= 6 and len(short) >= 0.7 * len(texts) and (len(visuals) >= 2 or len(cols) >= 3)


def _place_drawing(slide: SourceSlide, roles: dict[str, str], layout: LayoutInfo) -> SlidePlan:
    base = _place(slide, roles, layout)
    blocks = {b.id: b for b in slide.blocks}
    keep = {bid for bid, b in blocks.items()
            if b.kind in MEDIA or (b.kind == "text" and roles[bid] in _CARD_ROLES)}
    placements = [
        Placement(
            block_id=p.block_id,
            placeholder_idx=DRAWING if p.block_id in keep else (
                -1 if roles.get(p.block_id) in ("citation", "caption") else p.placeholder_idx
            ),
        )
        for p in base.placements
    ]
    return base.model_copy(update={"placements": placements})


def _drawing_layout(layouts: list[LayoutInfo]) -> LayoutInfo | None:
    """Layout chỉ có tiêu đề (nhiều chỗ nhất cho hình); không có thì layout tiêu đề + chữ."""
    only_title = [l for l in layouts if _kinds(l) == ["title"]]
    if only_title:
        return only_title[0]
    plain = [l for l in layouts if "title" in _kinds(l) and "body" in _kinds(l)
             and not {"picture", "table", "chart"} & set(_kinds(l))]
    return max(plain, key=lambda l: _area(_best_body(l)), default=None)


# ---------- phương án do code dựng ----------

Regen = Callable[[dict[str, str]], SlidePlan]


def _options(slide: SourceSlide, layouts: list[LayoutInfo],
             roles: dict[str, str]) -> list[tuple[SlidePlan, Regen]]:
    # thứ tự = thứ tự ưu tiên khi số slide bằng nhau: bố cục hợp ý nghĩa slide trước
    best = _choose_layout(slide, roles, layouts)
    gens: list[Regen] = []
    if _is_diagram(slide, roles):
        dl = _drawing_layout(layouts)
        if dl is not None:
            gens.append(lambda r, l=dl: _place_drawing(slide, r, l))
    gens += [lambda r, l=best: _place(slide, r, l),
                         lambda r, l=best: _place_spread(slide, r, l)]
    if _card_columns(slide, roles):
        for l in _column_layouts(layouts)[:1]:
            gens.append(lambda r, l=l: _place_cards(slide, r, l, _card_columns(slide, r) or []))
    has_pic = any(b.kind == "picture" for b in slide.blocks)
    alts = [l for l in layouts if "title" in _kinds(l) and "body" in _kinds(l)
            and ("picture" in _kinds(l)) == has_pic]
    for l in sorted(alts, key=lambda l: -_area(_best_body(l))):
        gens.append(lambda r, l=l: _place(slide, r, l))
        gens.append(lambda r, l=l: _place_spread(slide, r, l))
    by_layout: dict[int, tuple[int, tuple, SlidePlan, Regen]] = {}
    for order, g in enumerate(gens):
        plan = g(roles)
        if validate_plan(plan, slide, layouts):
            continue
        score = estimated_pages(plan, slide, layouts)
        prev = by_layout.get(plan.layout_index)
        if prev is None or score < prev[1]:
            by_layout[plan.layout_index] = (prev[0] if prev else order, score, plan, g)
    if not by_layout:  # luôn có ít nhất một phương án
        return [(_place(slide, roles, best), lambda r, l=best: _place(slide, r, l))]
    # code thử từng bố cục: ít slide nhất, không tràn, xếp trước (giữ thứ tự ưu tiên khi bằng nhau)
    ranked = sorted(by_layout.values(), key=lambda t: (t[1], t[0]))
    return [(plan, g) for _, _, plan, g in ranked][:3]


def estimated_pages(plan: SlidePlan, slide: SourceSlide, layouts: list[LayoutInfo]) -> tuple[int, int]:
    """(số đoạn không chia nổi, số slide cần dùng) khi đổ chữ theo phương án này."""
    layout = layouts[plan.layout_index]
    phs = {p.idx: p for p in layout.placeholders}
    blocks = {b.id: b for b in slide.blocks}
    groups: dict[int, list] = {}
    title_paras: list = []
    title_ph = next((p for p in layout.placeholders if p.kind == "title"), None)
    main = _best_body(layout)
    for pl in plan.placements:
        b = blocks.get(pl.block_id)
        ph = phs.get(pl.placeholder_idx)
        if b is not None and b.kind == "text" and ph is not None:
            if ph.kind == "body":
                groups.setdefault(ph.idx, []).extend(b.paragraphs)
            elif ph.kind == "title":
                title_paras.extend(b.paragraphs)
    if title_ph is not None and title_paras:
        _, excess, _ = split_title_overflow(title_paras, title_ph)
        if excess and main is not None:
            groups[main.idx] = excess + groups.get(main.idx, [])
    pages, stuck = 1, 0
    for idx, paras in groups.items():
        if fits(paras, phs[idx]):
            continue
        split, over = split_to_fit(paras, phs[idx])
        pages = max(pages, len(split))
        stuck += int(over)
    return stuck, pages


def candidates(slide: SourceSlide, layouts: list[LayoutInfo]) -> list[SlidePlan]:
    return [p for p, _ in _options(slide, layouts, _guess_roles(slide))]


def fallback_plan(slide: SourceSlide, layouts: list[LayoutInfo]) -> SlidePlan:
    return candidates(slide, layouts)[0]


class PlanChoice(BaseModel):
    option: int
    role_fixes: list[BlockRole] = []
    split_after_block_id: str | None = None
    image_query: str | None = None


def _describe(plan: SlidePlan, layouts: list[LayoutInfo]) -> str:
    layout = layouts[plan.layout_index]
    kinds = {p.idx: p.kind for p in layout.placeholders}
    groups: dict[str, list[str]] = {}
    for pl in plan.placements:
        name = "free area" if pl.placeholder_idx == -1 else f"{kinds.get(pl.placeholder_idx)}#{pl.placeholder_idx}"
        groups.setdefault(name, []).append(pl.block_id)
    return f'layout "{layout.name}": ' + "; ".join(f"{k}: {', '.join(v)}" for k, v in groups.items())


def _choice_prompt(slide: SourceSlide, roles: dict[str, str], opts, layouts, errors) -> str:
    lines = [f"SLIDE {slide.no} BLOCKS (id | kind | role guessed by code | text):"]
    for b in slide.blocks:
        t = block_text(b).replace("\n", " / ").replace(LINE_BREAK, " ")[:110]
        lines.append(f"{b.id} | {b.kind} | {roles[b.id]} | {t}")
    lines.append("\nOPTIONS:")
    for i, (plan, _) in enumerate(opts, start=1):
        lines.append(f"{i}. {_describe(plan, layouts)}")
    if errors:
        lines.append("\nYOUR PREVIOUS ANSWER WAS REJECTED:\n- " + "\n- ".join(errors))
    return "\n".join(lines)


def plan_slide(llm: LLM, slide: SourceSlide, layouts: list[LayoutInfo], *,
               retries: int = 2, cache: "PlanCache | None" = None) -> tuple[SlidePlan, bool]:
    """Code dựng tối đa 3 phương án; AI chỉ chọn một, sửa vai trò nếu cần, gợi ý chỗ chia và ảnh."""
    key = None
    if cache is not None:
        key = cache.key(getattr(llm, "model", None) or llm.name, slide, layouts)
        hit = cache.get(key)
        if hit is not None and not validate_plan(hit, slide, layouts):
            return hit, False
    plan, used_fallback = _plan_slide_ai(llm, slide, layouts, retries)
    if cache is not None and not used_fallback:
        cache.put(key, plan)
    return plan, used_fallback


def _plan_slide_ai(llm: LLM, slide: SourceSlide, layouts: list[LayoutInfo],
                   retries: int) -> tuple[SlidePlan, bool]:
    roles = _guess_roles(slide)
    opts = _options(slide, layouts, roles)
    ids = {b.id for b in slide.blocks}
    errors: list[str] | None = None
    for _ in range(retries + 1):
        try:
            ch = llm.complete_json(PLAN_CHOICE_SYSTEM, _choice_prompt(slide, roles, opts, layouts, errors),
                                   PlanChoice)
        except (LLMError, ValidationError) as e:
            errors = [f"invalid answer: {str(e)[:200]}"]
            continue
        errors = []
        if not 1 <= ch.option <= len(opts):
            errors.append(f"option must be between 1 and {len(opts)}")
        new_roles = dict(roles)
        for fix in ch.role_fixes:
            if fix.block_id not in ids:
                errors.append(f"unknown block_id {fix.block_id}")
            else:
                new_roles[fix.block_id] = fix.role
        if errors:
            continue
        plan = opts[ch.option - 1][1](new_roles)
        plan = plan.model_copy(update={"split_after_block_id": ch.split_after_block_id,
                                       "image_query": ch.image_query or None})
        errors = validate_plan(plan, slide, layouts)
        if not errors:
            return plan, False
    return opts[0][0], True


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

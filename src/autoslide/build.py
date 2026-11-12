"""Dựng slide mới từ template theo kế hoạch: chữ, notes, chia slide, slide section."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Pt

from .build_media import content_area
from .fit import INSET, measure_height, split_to_fit
from .model import LINE_BREAK, Block, LayoutInfo, Paragraph, PlaceholderInfo, Run, SlidePlan, SourceSlide
from .template import blank_from_template, read_layouts
from .verify import normalize

if TYPE_CHECKING:
    from .build_media import MediaPlacer
    from .images import ChosenImage

MEDIA_KINDS = ("picture", "table", "group", "chart", "other")
TIGHT = 0.85  # hệ số chiều cao ô chữ khi chia lại slide bị tràn
OVERFLOW_MSG = "Có đoạn quá dài, không chia nhỏ hơn được — cần xem lại"
NO_MEDIA_MSG = "Chưa chép được hình/bảng sang slide mới"
DRAWING_MSG = "Giữ nguyên bố cục sơ đồ/thẻ của slide gốc (chữ trong đó giữ kiểu cũ) — nên xem lại"
HANDMADE_MSG = "Hình/biểu đồ vẽ tay được chép nguyên — nên xem lại"
OBJECT_MSG = "Đối tượng SmartArt/OLE được chép nguyên — nên xem lại"


@dataclass
class BuiltSlide:
    source_no: int
    layout_index: int
    part: int
    parts: int
    overflow_flag: bool = False


@dataclass
class BuildResult:
    slides: list[BuiltSlide] = field(default_factory=list)
    dropped_texts: set[str] = field(default_factory=set)
    section_slides: list[int] = field(default_factory=list)
    flagged: list[tuple[int, str]] = field(default_factory=list)
    split_pieces: dict[str, list[str]] = field(default_factory=dict)

    def output_sources(self) -> list[int | None]:
        """Số slide gốc của từng slide trong file kết quả (None = slide chương chèn thêm)."""
        secs = set(self.section_slides)
        it = iter(self.slides)
        return [None if i in secs else next(it).source_no
                for i in range(1, len(self.slides) + len(self.section_slides) + 1)]


# ---------- ghi chữ ----------

def _no_autofit(tf) -> None:
    """Tắt mọi kiểu tự co chữ (ghi đè cả autofit kế thừa từ layout)."""
    tf.auto_size = MSO_AUTO_SIZE.NONE


def write_paragraphs(tf, paras: list[Paragraph], size_pt: float | None = None) -> None:
    tf.clear()
    _no_autofit(tf)
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = para.level
        for run in para.runs:
            if run.text == LINE_BREAK:
                p.add_line_break()
                continue
            r = p.add_run()
            r.text = run.text
            f = r.font
            if run.bold is not None:
                f.bold = run.bold
            if run.italic is not None:
                f.italic = run.italic
            if run.underline is not None:
                f.underline = run.underline
            if run.baseline is not None:
                r._r.get_or_add_rPr().set("baseline", str(run.baseline))
            if size_pt:
                f.size = Pt(size_pt)


def _append_suffix(paras: list[Paragraph], suffix: str) -> list[Paragraph]:
    if not paras:
        return paras
    last = paras[-1]
    return paras[:-1] + [Paragraph(runs=last.runs + [Run(suffix)], level=last.level)]


# ---------- chia trang ----------

def _record_pieces(orig: list[Paragraph], pages: list[list[Paragraph]], into: dict) -> None:
    flat = [p for page in pages for p in page]
    i = 0
    for p in orig:
        acc, pieces = "", []
        while i < len(flat) and len(acc) < len(p.text):
            acc += flat[i].text
            pieces.append(flat[i].text)
            i += 1
        if len(pieces) > 1:
            into[normalize(p.text)] = pieces


def _paginate(groups: dict[int, list[Paragraph]], phs: dict[int, PlaceholderInfo],
              result: BuildResult, no: int) -> tuple[list[dict[int, list[Paragraph]]], bool]:
    """Chia nội dung từng placeholder body; trang k của slide lấy trang k của mỗi placeholder."""
    paged: dict[int, list[list[Paragraph]]] = {}
    overflow = False
    for idx, paras in groups.items():
        ph = phs[idx]
        if ph.kind != "body":
            paged[idx] = [paras]
            continue
        pages, over = split_to_fit(paras, ph)
        overflow |= over
        _record_pieces(paras, pages, result.split_pieces)
        paged[idx] = pages
    n = max((len(v) for v in paged.values()), default=1)
    return [{idx: (v[k] if k < len(v) else []) for idx, v in paged.items()} for k in range(n)], overflow


# ---------- dựng ----------

def _ph_shape(slide, idx: int):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == idx:
            return ph
    return None


def _remove_unused(slide, used: set[int]) -> None:
    for ph in list(slide.placeholders):
        if ph.placeholder_format.idx not in used:
            ph._element.getparent().remove(ph._element)


def _add_text_box(slide, paras: list[Paragraph], box, size_pt: float) -> None:
    l, t, w, h = box
    tb = slide.shapes.add_textbox(l, t, w, h)
    tb.text_frame.word_wrap = True
    write_paragraphs(tb.text_frame, paras, size_pt=size_pt)


_MEDIA_PH = {"picture": "picture", "table": "table", "chart": "chart"}
_GAP = 91440  # 0.1 inch


def _single_into_placeholder(targets, phs: dict[int, PlaceholderInfo]) -> bool:
    if len(targets) != 1:
        return False
    b, idx = targets[0]
    ph = phs.get(idx)
    return ph is not None and _MEDIA_PH.get(b.kind) == ph.kind


def _plan_geometry(targets, phs, area, main: PlaceholderInfo | None, main_has_text: bool,
                   free_text: list[Paragraph], small_pt: float):
    """Quyết định hình học TRƯỚC khi chia trang: ô thân bài hiệu dụng, vùng đặt hình, ô chữ phụ.
    Trả (phs_hiệu_dụng, vùng_hình | None, ô_chữ_phụ | None)."""
    eff = dict(phs)
    region = None
    if targets and not _single_into_placeholder(targets, phs):
        box = next((p for p in phs.values() if p.kind in ("picture", "table", "chart")), None)
        if box is not None:
            region = (box.left, box.top, box.width, box.height)
        elif main is not None and main_has_text:
            text_w = int(main.width * 0.55)
            eff[main.idx] = replace(main, width=text_w)
            region = (main.left + text_w + _GAP, main.top, main.width - text_w - _GAP, main.height)
        else:
            region = area
    free_box = None
    if free_text:
        l, t, w, h = (main.left, main.top, main.width, main.height) if main is not None else area
        need = measure_height(free_text, w - INSET, small_pt) + _GAP
        if main is not None and main_has_text:
            m = eff[main.idx]
            eff[main.idx] = replace(m, height=max(m.height - need - _GAP, m.height // 3))
            top = m.top + eff[main.idx].height + _GAP
        else:
            top = t + h - need
        free_box = (l, top, w, need)
        if region is not None and region[1] + region[3] > top:
            region = (region[0], region[1], region[2], max(top - _GAP - region[1], region[3] // 3))
    return eff, region, free_box


def _place_media(slide, targets, phs: dict[int, PlaceholderInfo], region, used: set[int], media) -> None:
    if _single_into_placeholder(targets, phs):
        b, idx = targets[0]
        media.place(slide, b, phs[idx])
        if b.kind == "picture":  # ảnh thay thế chính placeholder; bảng/biểu đồ là shape mới
            used.add(idx)
        return
    l, t, w, h = region
    n = len(targets)
    cols = math.ceil(math.sqrt(n * (w / h if h else 1) / (4 / 3)))
    cols = max(1, min(n, cols))
    rows = math.ceil(n / cols)
    cw, ch = (w - _GAP * (cols - 1)) // cols, (h - _GAP * (rows - 1)) // rows
    for i, (b, _) in enumerate(targets):
        r, c = divmod(i, cols)
        media.place(slide, b, (l + c * (cw + _GAP), t + r * (ch + _GAP), cw, ch))


def _insert_extra_image(slide, ph_info: PlaceholderInfo, img, slide_h: int) -> None:
    import io
    from PIL import Image
    from .build_media import crop_fractions
    ph = _ph_shape(slide, ph_info.idx)
    pic = ph.insert_picture(io.BytesIO(img.blob))
    with Image.open(io.BytesIO(img.blob)) as im:
        iw, ih = im.size
    pic.crop_left, pic.crop_top, pic.crop_right, pic.crop_bottom = crop_fractions(iw, ih, pic.width, pic.height)
    h = int(Pt(14))
    top = pic.top + pic.height
    if top + h > slide_h:
        top = pic.top + pic.height - h
    tb = slide.shapes.add_textbox(pic.left, top, pic.width, h)
    write_paragraphs(tb.text_frame, [Paragraph(runs=[Run(img.credit_line)])], size_pt=8)


_NUMBERED = re.compile(r"^\s*(\d{1,3})[.)]\s")


def _number_order(blocks: list[list[Paragraph]]) -> list[list[Paragraph]]:
    """Danh sách tài liệu tham khảo đánh số (1. 2. 3. …) được xếp lại theo số thứ tự,
    vì bản gốc hay chia 2 cột mà thứ tự đọc theo hàng sẽ làm xen kẽ."""
    nums = [_NUMBERED.match(b[0].text) if b else None for b in blocks]
    if len(blocks) < 2 or not all(nums):
        return blocks
    return [b for _, b in sorted(zip((int(m.group(1)) for m in nums), blocks), key=lambda t: t[0])]


def _continuation_layout(layout: LayoutInfo, layouts: list[LayoutInfo]) -> LayoutInfo:
    """Layout cho slide phần 2 trở đi: nếu layout gốc có khung ảnh/bảng/biểu đồ thì đổi sang layout
    chỉ có tiêu đề + chữ (ô chữ lớn nhất), để không hiện khung hình trống."""
    if not any(p.kind in ("picture", "table", "chart") for p in layout.placeholders):
        return layout
    text_only = [l for l in layouts
                 if any(p.kind == "title" for p in l.placeholders)
                 and any(p.kind == "body" for p in l.placeholders)
                 and not any(p.kind in ("picture", "table", "chart") for p in l.placeholders)]
    if not text_only:
        return layout
    return max(text_only, key=lambda l: max(p.width * p.height for p in l.placeholders if p.kind == "body"))


def _remap_page(page: dict[int, list[Paragraph]], phs: dict[int, PlaceholderInfo],
                cont: LayoutInfo) -> dict[int, list[Paragraph]]:
    title = next(p.idx for p in cont.placeholders if p.kind == "title")
    body = max((p for p in cont.placeholders if p.kind == "body"), key=lambda p: p.width * p.height)
    out: dict[int, list[Paragraph]] = {title: [], body.idx: []}
    for idx, paras in page.items():
        out[title if phs[idx].kind == "title" else body.idx].extend(paras)
    return out


def _write_notes(slide, paras: list[Paragraph]) -> None:
    tf = slide.notes_slide.notes_text_frame
    write_paragraphs(tf, paras)


def _title_ph(layout: LayoutInfo) -> PlaceholderInfo | None:
    return next((p for p in layout.placeholders if p.kind == "title"), None) or \
        next((p for p in layout.placeholders if p.kind == "body"), None)


def build_deck(template: Path, source: list[SourceSlide], plans: list[SlidePlan], out: Path, *,
               texts: dict[str, list[Paragraph]] | None = None,
               notes: dict[int, list[Paragraph]] | None = None,
               cont_suffix: str = " (tiếp)", section_layout: int | None = None,
               media: "MediaPlacer | None" = None,
               extra_images: "dict[int, ChosenImage] | None" = None,
               tight: set[int] | None = None) -> BuildResult:
    """`tight`: các slide gốc bị phát hiện tràn chữ khi render — chia với ô chữ thấp hơn 15%."""
    texts = texts or {}
    notes = notes or {}
    extra_images = extra_images or {}
    layouts = read_layouts(template)
    prs = blank_from_template(template)
    result = BuildResult()
    prev_label: str | None = None

    for src, plan in zip(source, plans):
        blocks: dict[str, Block] = {b.id: b for b in src.blocks}
        roles = {r.block_id: r.role for r in plan.roles}
        paras_of = lambda bid: texts.get(bid, blocks[bid].paragraphs)  # noqa: E731
        layout = layouts[plan.layout_index]
        phs = {p.idx: p for p in layout.placeholders}
        area = content_area(layout, prs.slide_width, prs.slide_height)
        body_pt = next((p.font_pt for p in layout.placeholders if p.kind == "body"), 18.0)

        for bid, role in roles.items():
            if role == "footer" and bid in blocks:
                result.dropped_texts |= {p.text for p in paras_of(bid)}

        # slide section khi đổi chương
        labels = [bid for bid, r in roles.items() if r == "section_label" and bid in blocks]
        label_paras = [p for bid in labels for p in paras_of(bid)]
        label = " ".join(p.text for bid in labels for p in blocks[bid].paragraphs) or None  # so theo chữ gốc
        placed_ids = {pl.block_id for pl in plan.placements}
        unplaced_labels: list[Paragraph] = []
        if label:
            if section_layout is not None:
                if label != prev_label:
                    sec_layout = layouts[section_layout]
                    s = prs.slides.add_slide(prs.slide_layouts[section_layout])
                    tph = _title_ph(sec_layout)
                    write_paragraphs(_ph_shape(s, tph.idx).text_frame, label_paras)
                    _remove_unused(s, {tph.idx})
                    result.section_slides.append(len(prs.slides))
            elif not (set(labels) & placed_ids):
                unplaced_labels = label_paras
            prev_label = label

        main = max((p for p in layout.placeholders if p.kind == "body"),
                   key=lambda p: p.width * p.height, default=None)
        small_pt = body_pt * 0.6

        # gom khối theo placeholder
        groups: dict[int, list[Paragraph]] = {}
        media_targets: list[tuple[Block, int]] = []
        free_blocks: list[list[Paragraph]] = []
        title_paras: list[Paragraph] = []
        split_at = plan.split_after_block_id
        groups_after: dict[int, list[Paragraph]] = {}
        after = False
        drawing: list[Block] = []
        for pl in plan.placements:
            b = blocks.get(pl.block_id)
            if b is None or roles.get(b.id) in ("footer",):
                continue
            if pl.placeholder_idx == -2:
                drawing.append(b)
                continue
            if roles.get(b.id) == "section_label" and section_layout is not None:
                continue  # nhãn chương đã nằm trên slide chương
            if b.kind in MEDIA_KINDS:
                media_targets.append((b, pl.placeholder_idx))
                continue
            if pl.placeholder_idx == -1 or pl.placeholder_idx not in phs:
                if roles.get(b.id) in ("citation", "caption") or main is None:
                    free_blocks.append(paras_of(b.id))
                    continue
                pl = pl.model_copy(update={"placeholder_idx": main.idx})
            if phs[pl.placeholder_idx].kind == "title":
                title_paras += paras_of(b.id)
            target = groups_after if after else groups
            target.setdefault(pl.placeholder_idx, []).extend(paras_of(b.id))
            if b.id == split_at:
                after = True

        free_text = [p for paras in _number_order(free_blocks) for p in paras]
        main_has_text = main is not None and (main.idx in groups or main.idx in groups_after)
        eff, region, free_box = _plan_geometry(media_targets if media is not None else [], phs, area,
                                               main, main_has_text, free_text, small_pt)
        if tight and src.no in tight:
            eff = {i: replace(p, height=int(p.height * TIGHT)) if p.kind == "body" else p for i, p in eff.items()}
        title_idx = next((i for i, p in phs.items() if p.kind == "title"), None)
        pages, overflow = _paginate(groups, eff, result, src.no)
        if groups_after:
            more, over2 = _paginate(groups_after, eff, result, src.no)
            overflow |= over2
            pages += more
        if title_idx is not None:
            for k, page in enumerate(pages):
                page[title_idx] = title_paras if k == 0 else _append_suffix(title_paras, cont_suffix)
        if overflow:
            result.flagged.append((src.no, OVERFLOW_MSG))

        cont = _continuation_layout(layout, layouts)
        for k, page in enumerate(pages):
            if k > 0 and cont is not layout:  # phần sau không có hình: dùng layout chỉ có chữ
                page = _remap_page(page, phs, cont)
                slide = prs.slides.add_slide(prs.slide_layouts[cont.index])
                used = set()
                for idx, paras in page.items():
                    shape = _ph_shape(slide, idx)
                    if shape is not None and paras:
                        write_paragraphs(shape.text_frame, paras)
                        used.add(idx)
                _write_notes(slide, [])
                _remove_unused(slide, used)
                result.slides.append(BuiltSlide(src.no, cont.index, k + 1, len(pages),
                                                overflow and k == len(pages) - 1))
                continue
            slide = prs.slides.add_slide(prs.slide_layouts[plan.layout_index])
            used: set[int] = set()
            for idx, paras in page.items():
                shape = _ph_shape(slide, idx)
                if shape is None or not paras:
                    continue
                write_paragraphs(shape.text_frame, paras)
                if eff[idx] is not phs[idx]:
                    g = eff[idx]
                    shape.left, shape.top, shape.width, shape.height = g.left, g.top, g.width, g.height
                used.add(idx)
            if k == 0:
                if media_targets and media is None:
                    result.flagged += [(src.no, NO_MEDIA_MSG)] * len(media_targets)
                elif media_targets:
                    _place_media(slide, media_targets, phs, region, used, media)
                    result.flagged += [(src.no, HANDMADE_MSG) for b, _ in media_targets
                                       if b.kind in ("group", "chart")]
                    result.flagged += [(src.no, OBJECT_MSG) for b, _ in media_targets if b.kind == "other"]
                img = extra_images.get(src.no)
                pic_ph = next((p for p in layout.placeholders if p.kind == "picture" and p.idx not in used), None)
                if drawing:
                    if media is None:
                        result.flagged.append((src.no, NO_MEDIA_MSG))
                    else:
                        l, t, w, h = area
                        if free_box is not None:
                            h = max(free_box[1] - _GAP - t, h // 3)
                        media.place_drawing(slide, drawing, (l, t, w, h))
                        result.flagged.append((src.no, DRAWING_MSG))
                if img is not None and pic_ph is not None:
                    _insert_extra_image(slide, pic_ph, img, prs.slide_height)
                    used.add(pic_ph.idx)
                if free_box is not None:
                    _add_text_box(slide, free_text, free_box, small_pt)
                if unplaced_labels:
                    lh = measure_height(unplaced_labels, area[2] - INSET, small_pt) + _GAP
                    _add_text_box(slide, unplaced_labels, (area[0], max(0, area[1] - lh), area[2], lh), small_pt)
                _write_notes(slide, notes.get(src.no, src.notes))
            else:
                _write_notes(slide, [])
            _remove_unused(slide, used)
            result.slides.append(BuiltSlide(src.no, plan.layout_index, k + 1, len(pages),
                                            overflow and k == len(pages) - 1))

    prs.save(str(out))
    return result

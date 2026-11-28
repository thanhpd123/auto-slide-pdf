"""Nối các bước làm đẹp slide cũ và viết báo cáo tiếng Việt."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from pptx import Presentation

from .ai.base import LLM
from .analyze import pick_section_layout, plan_slide
from .build import build_deck
from .build_media import MediaPlacer
from .cache import DEFAULT_DIR as DEFAULT_CACHE_DIR, PlanCache
from .extract import block_text, extract_deck
from .images import choose_images, write_credits
from .model import SourceSlide
from .render import RenderError, find_overflows, find_soffice, pdf_to_pngs, to_pdf
from .template import TemplateError, open_presentation, read_layouts
from .translate import translate_deck, write_bilingual
from .verify import TextCheck, expected_paragraphs, verify_text

_VI_CHARS = re.compile(r"[ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]", re.I)
OVERFLOW_RENDER_MSG = "Chữ vẫn tràn khung trên bản render — cần xem lại"
NO_RENDER_MSG = "Không tạo được ảnh xem trước vì máy chưa cài LibreOffice"


class InputError(Exception):
    pass


@dataclass
class Options:
    target_lang: str | None = None
    keep_terms: list[str] = field(default_factory=list)
    add_images: bool = True
    export_pdf: bool = False
    previews: bool = True
    workers: int = 3  # số slide gửi AI cùng lúc
    cache_dir: Path | None = DEFAULT_CACHE_DIR  # None = không lưu kết quả AI


@dataclass
class Report:
    split: list[tuple[int, int]]
    layouts: list[tuple[int, str]]
    flagged: list[tuple[int, str]]
    dropped: list[str]
    fallback_slides: list[int]
    text_check: TextCheck | None

    def to_vietnamese(self) -> str:
        out = ["BÁO CÁO LÀM ĐẸP SLIDE", "=" * 21, ""]
        if self.text_check is None:
            out.append("Kiểm tra chữ: bỏ qua (đã dịch sang ngôn ngữ khác — xem file đối chiếu song ngữ).")
        elif self.text_check.ok:
            out.append("Kiểm tra chữ: ĐẠT — không mất, không thêm, không đổi chữ nào"
                       " (so với bản gốc, hoặc với bản dịch nếu có dịch).")
        else:
            out.append("Kiểm tra chữ: CHƯA ĐẠT — xem các dòng 'Thiếu chữ' / 'Thừa chữ' bên dưới.")
        out += ["", "Slide bị chia (vì nhiều chữ):"]
        out += [f"  - Slide {no}: chia thành {n} slide" for no, n in self.split] or ["  (không có)"]
        out += ["", "Bố cục đã chọn:"]
        out += [f"  - Slide {no}: {name}" for no, name in self.layouts]
        out += ["", "Cần xem lại:"]
        out += [f"  - {'Chung' if no == 0 else f'Slide {no}'}: {msg}" for no, msg in self.flagged] or ["  (không có)"]
        if self.dropped:
            out += ["", "Chữ đã bỏ (footer cũ, template đã có số trang):"]
            out += [f"  - {t}" for t in self.dropped]
        if self.fallback_slides:
            out += ["", "Slide AI chọn chưa tốt nên dùng luật dự phòng: "
                    + ", ".join(str(n) for n in self.fallback_slides)]
        return "\n".join(out) + "\n"


@dataclass
class Result:
    pptx: Path
    pdf: Path | None
    previews: list[Path]
    credits: Path | None
    bilingual: Path | None
    report: Report


def check_inputs(source: Path, template: Path):
    for path, label in ((source, "slide cũ"), (template, "template")):
        if not Path(path).exists():
            raise InputError(f"Không tìm thấy file {label} '{Path(path).name}'.")
        try:
            open_presentation(path)
        except Exception as e:  # zip hỏng, .ppt đổi đuôi, ...
            raise InputError(f"Không đọc được file '{Path(path).name}'. "
                             "Hãy lưu lại dưới dạng .pptx rồi thử lại.") from e
    try:
        return read_layouts(template)
    except TemplateError as e:
        raise InputError("Template không có bố cục nào có ô nội dung — hãy chọn template khác.") from e


def detect_lang(slides: list[SourceSlide]) -> str:
    text = " ".join(block_text(b) for s in slides for b in s.blocks)
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "other"
    return "vi" if len(_VI_CHARS.findall(text)) / len(letters) >= 0.05 else "other"


def _dedup(items):
    seen, out = set(), []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def restyle(source: Path, template: Path, out_dir: Path, llm: LLM, options: Options = Options(),
            progress: Callable[[str], None] = lambda m: None) -> Result:
    source, template, out_dir = Path(source), Path(template), Path(out_dir)
    layouts = check_inputs(source, template)
    out_dir.mkdir(parents=True, exist_ok=True)
    flagged: list[tuple[int, str]] = []

    progress("Đang đọc slide cũ…")
    slides = extract_deck(source)
    section_layout = pick_section_layout(layouts)

    cache = PlanCache(options.cache_dir) if options.cache_dir is not None else None
    results: dict[int, tuple] = {}
    with ThreadPoolExecutor(max_workers=max(1, options.workers)) as ex:
        futures = {ex.submit(plan_slide, llm, s, layouts, cache=cache): s.no for s in slides}
        for done, fut in enumerate(as_completed(futures), start=1):
            results[futures[fut]] = fut.result()
            progress(f"Đã chọn bố cục {done}/{len(slides)} slide…")
    plans = [results[s.no][0] for s in slides]
    fallback = [s.no for s in slides if results[s.no][1]]

    texts = notes_tr = None
    bilingual = None
    if options.target_lang:
        progress("Đang dịch…")
        citations = {r.block_id for p in plans for r in p.roles if r.role == "citation"}
        citations |= {pl.block_id for p in plans for pl in p.placements if pl.placeholder_idx == -2}
        texts, notes_tr, tr_flags = translate_deck(llm, slides, options.target_lang, options.keep_terms,
                                                   workers=options.workers, keep_ids=citations)
        flagged += tr_flags
        bilingual = write_bilingual(out_dir / "doi-chieu-ban-dich.html", slides, texts, notes_tr)
        lang = "vi" if options.target_lang.lower().startswith("vi") else "other"
    else:
        lang = detect_lang(slides)
    cont_suffix = " (tiếp)" if lang == "vi" else " (cont.)"

    chosen, credits_path = {}, None
    if options.add_images:
        progress("Đang tìm ảnh minh hoạ…")
        chosen, credits, img_flags = choose_images(slides, plans, layouts, llm, out_dir, lang=lang)
        flagged += img_flags
        if credits:
            credits_path = write_credits(out_dir / "images" / "credits.txt", credits)

    out_pptx = out_dir / f"{source.stem}-moi.pptx"
    expected = expected_paragraphs(source, slides, texts, notes_tr) if options.target_lang else None
    tight: set[int] = set()
    pdf, previews = None, []
    for attempt in range(2):
        progress("Đang dựng slide mới…" if attempt == 0 else "Đang chia lại các slide bị tràn chữ…")
        built = build_deck(template, slides, plans, out_pptx, texts=texts, notes=notes_tr,
                           cont_suffix=cont_suffix, section_layout=section_layout,
                           media=MediaPlacer(Presentation(str(source))), extra_images=chosen, tight=tight)
        progress("Đang kiểm tra chữ…")
        check = verify_text(source, out_pptx, dropped=built.dropped_texts, allowed_suffixes=(cont_suffix,),
                            split_pieces=built.split_pieces, joined_pieces=built.joined_pieces,
                            allowed_extra={c.credit_line for c in chosen.values()}, expected=expected)
        overflowing: set[int] = set()
        render_flags: list[tuple[int, str]] = []
        if options.export_pdf or options.previews:
            if find_soffice() is None:
                render_flags.append((0, NO_RENDER_MSG))
            else:
                progress("Đang tạo ảnh xem trước và soát chữ tràn…")
                try:
                    pdf_dir = out_dir if options.export_pdf else out_dir / "_render"
                    tmp_pdf = to_pdf(out_pptx, pdf_dir)
                    sources = built.output_sources()
                    overflowing = {sources[i - 1] for i in find_overflows(out_pptx, tmp_pdf)
                                   if 0 < i <= len(sources) and sources[i - 1] is not None}
                    if options.previews:
                        previews = pdf_to_pngs(tmp_pdf, out_dir / "xem-truoc")
                    pdf = tmp_pdf if options.export_pdf else None
                except RenderError as e:
                    render_flags.append((0, str(e)))
        if not overflowing - tight or attempt == 1:
            break
        tight |= overflowing
    flagged += built.flagged + render_flags
    flagged += [(no, OVERFLOW_RENDER_MSG) for no in sorted(overflowing)]
    flagged += [(0, f"Thiếu chữ: {t}") for t in check.missing]
    flagged += [(0, f"Thừa chữ: {t}") for t in check.extra]

    parts: dict[int, int] = {}
    for b in built.slides:
        parts[b.source_no] = b.parts
    report = Report(
        split=[(no, n) for no, n in parts.items() if n > 1],
        layouts=[(s.no, layouts[p.layout_index].name) for s, p in zip(slides, plans)],
        flagged=_dedup(flagged), dropped=sorted(built.dropped_texts),
        fallback_slides=fallback, text_check=check)
    (out_dir / "report.txt").write_text(report.to_vietnamese(), encoding="utf-8")
    progress("Xong.")
    return Result(pptx=out_pptx, pdf=pdf, previews=previews, credits=credits_path,
                  bilingual=bilingual, report=report)

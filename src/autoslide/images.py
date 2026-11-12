"""Tìm ảnh minh hoạ có giấy phép tự do trên Wikimedia Commons."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path

import httpx
from PIL import Image
from pydantic import BaseModel

from .ai.base import LLM, LLMError
from .extract import block_text
from .model import LayoutInfo, SlidePlan, SourceSlide
from .prompts import IMAGE_CHECK_SYSTEM

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "AutoSlide/0.1 (https://github.com/thanhpd123/auto-slide-pdf)"}
MAX_BYTES = 5 * 1024 * 1024
MAX_CHARS = 400
NO_VISION_MSG = "Ảnh chưa được AI xem lại — bác sĩ nên kiểm tra"
NOT_FOUND_MSG = "Không tìm được ảnh minh hoạ phù hợp"
_LICENSE = re.compile(r"(public domain|pd(-[\w.-]+)?|cc0( 1\.0)?|cc[ -]by(-sa)?( \d\.\d)?( [a-z]{2,3})?)", re.I)
_TAG = re.compile(r"<[^>]+>")


@dataclass
class ImageCandidate:
    title: str
    file_url: str
    page_url: str
    author: str
    license: str
    width: int
    height: int


@dataclass
class ChosenImage:
    blob: bytes
    credit_line: str
    path: Path


class ImageVerdict(BaseModel):
    relevant: bool
    reason: str


def license_ok(short_name: str) -> bool:
    return bool(_LICENSE.fullmatch(short_name.strip()))


def search_commons(query: str, limit: int = 8, http: httpx.Client | None = None) -> list[ImageCandidate]:
    http = http or httpx.Client(timeout=20, headers=UA)
    params = {"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
              "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": limit,
              "prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": 1600}
    data = http.get(API, params=params, headers=UA).json()
    pages = sorted(data.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    out = []
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        lic = meta.get("LicenseShortName", {}).get("value", "")
        if not license_ok(lic) or info.get("width", 0) < 800:
            continue
        author = _TAG.sub("", meta.get("Artist", {}).get("value", "")).strip() or "Unknown"
        out.append(ImageCandidate(title=page.get("title", ""),
                                  file_url=info.get("thumburl") or info.get("url", ""),
                                  page_url=info.get("descriptionurl", ""), author=author, license=lic,
                                  width=info.get("width", 0), height=info.get("height", 0)))
    return out


def slide_wants_image(slide: SourceSlide, plan: SlidePlan, layout: LayoutInfo) -> bool:
    if not plan.image_query:
        return False
    if any(b.kind in ("table", "chart", "group", "picture") for b in slide.blocks):
        return False
    if sum(len(block_text(b)) for b in slide.blocks) > MAX_CHARS:
        return False
    return any(p.kind == "picture" for p in layout.placeholders)


def check_image(llm: LLM, img: bytes, slide_title: str, query: str) -> bool:
    if not llm.supports_images:
        return True
    try:
        v = llm.complete_json(IMAGE_CHECK_SYSTEM,
                              f"Slide title: {slide_title}\nSearch query: {query}", ImageVerdict, images=[img])
    except LLMError:
        return False
    return v.relevant


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "image"


def _title_of(slide: SourceSlide, plan: SlidePlan) -> str:
    roles = {r.block_id: r.role for r in plan.roles}
    for b in slide.blocks:
        if roles.get(b.id) == "title":
            return block_text(b)
    return ""


def choose_images(slides: list[SourceSlide], plans: list[SlidePlan], layouts: list[LayoutInfo], llm: LLM,
                  out_dir: Path, http: httpx.Client | None = None, lang: str = "vi"
                  ) -> tuple[dict[int, ChosenImage], list[dict], list[tuple[int, str]]]:
    http = http or httpx.Client(timeout=30, headers=UA, follow_redirects=True)
    chosen: dict[int, ChosenImage] = {}
    credits: list[dict] = []
    flagged: list[tuple[int, str]] = []
    for s, plan in zip(slides, plans):
        if not slide_wants_image(s, plan, layouts[plan.layout_index]):
            continue
        title = _title_of(s, plan)
        try:
            cands = search_commons(plan.image_query, http=http)
        except (httpx.HTTPError, ValueError):
            cands = []
        for c in cands:
            blob = _download(http, c.file_url)
            if blob is None:
                continue
            if not check_image(llm, blob, title, plan.image_query):
                continue
            if not llm.supports_images:
                flagged.append((s.no, NO_VISION_MSG))
            ext = c.file_url.rsplit(".", 1)[-1].lower()[:4] or "jpg"
            img_dir = out_dir / "images"
            img_dir.mkdir(parents=True, exist_ok=True)
            path = img_dir / f"slide{s.no:02d}_{_slug(plan.image_query)}.{ext}"
            path.write_bytes(blob)
            label = "Ảnh" if lang == "vi" else "Image"
            chosen[s.no] = ChosenImage(blob=blob, path=path,
                                       credit_line=f"{label}: {c.author}, {c.license}, Wikimedia Commons")
            credits.append({"file": path.name, "used_on": f"Slide {s.no} - {title}", "title": c.title,
                            "source": c.page_url, "file_url": c.file_url, "author": c.author,
                            "license": c.license})
            break
        else:
            flagged.append((s.no, NOT_FOUND_MSG))
    return chosen, credits, flagged


_OK_FORMATS = {"PNG", "JPEG", "GIF", "BMP", "TIFF"}


def _download(http: httpx.Client, url: str) -> bytes | None:
    """Tải ảnh tối đa MAX_BYTES; trả None nếu lỗi, quá lớn, hoặc không phải ảnh dùng được trong slide."""
    try:
        with http.stream("GET", url, headers=UA) as r:
            if r.status_code != 200:
                return None
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf += chunk
                if len(buf) > MAX_BYTES:
                    return None
    except httpx.HTTPError:
        return None
    try:
        with Image.open(io.BytesIO(bytes(buf))) as im:
            if im.format not in _OK_FORMATS:
                return None
            im.verify()
    except Exception:
        return None
    return bytes(buf)


def write_credits(path: Path, credits: list[dict]) -> Path:
    lines = ["Image credits", "=============", "",
             "All images come from Wikimedia Commons. Each slide also shows a short credit line.", ""]
    for c in credits:
        lines += [c["file"], f"  Used on:  {c['used_on']}", f"  Title:    {c['title']}",
                  f"  Source:   {c['source']}", f"  File URL: {c['file_url']}",
                  f"  Author:   {c['author']}", f"  License:  {c['license']}", ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path

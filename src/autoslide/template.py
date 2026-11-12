"""Đọc layout của template và tạo bản trắng từ template."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER

from .model import LayoutInfo, PlaceholderInfo

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main"}

_KIND = {
    PP_PLACEHOLDER.TITLE: "title", PP_PLACEHOLDER.CENTER_TITLE: "title",
    PP_PLACEHOLDER.BODY: "body", PP_PLACEHOLDER.OBJECT: "body", PP_PLACEHOLDER.SUBTITLE: "body",
    PP_PLACEHOLDER.PICTURE: "picture", PP_PLACEHOLDER.TABLE: "table", PP_PLACEHOLDER.CHART: "chart",
}
_SKIP = {PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER}
_DEFAULT_PT = {"title": 32.0}


class TemplateError(Exception):
    pass


def _lvl1_size(el) -> float | None:
    if el is None:
        return None
    for path in ("./p:txBody/a:lstStyle/a:lvl1pPr/a:defRPr", "./a:lvl1pPr/a:defRPr"):
        found = el.find(path, NS)
        if found is not None and found.get("sz"):
            return int(found.get("sz")) / 100
    return None


def _lvl1(el):
    if el is None:
        return None
    found = el.find("./p:txBody/a:lstStyle/a:lvl1pPr", NS)
    return found if found is not None else el.find("./a:lvl1pPr", NS)


def _style_chain(ph, master, kind: str) -> list:
    """lvl1pPr theo thứ tự ưu tiên: ô trên layout → ô trên master → kiểu chữ của master."""
    chain = [_lvl1(ph._element)]
    mph = _master_ph(master, ph.placeholder_format.type)
    if mph is not None:
        chain.append(_lvl1(mph._element))
    styles = master._element.find("./p:txStyles", NS)
    if styles is not None:
        chain.append(_lvl1(styles.find("p:titleStyle" if kind == "title" else "p:bodyStyle", NS)))
    return [x for x in chain if x is not None]


def _spacing(chain) -> tuple[float, float | None]:
    line, para = 1.0, None
    for lvl in reversed(chain):  # áp từ chung → riêng
        pct = lvl.find("./a:lnSpc/a:spcPct", NS)
        if pct is not None and pct.get("val"):
            line = int(pct.get("val")) / 100000
        parts = [lvl.find(f"./a:{t}/a:spcPts", NS) for t in ("spcBef", "spcAft")]
        if any(p is not None for p in parts):
            para = sum(int(p.get("val")) / 100 for p in parts if p is not None and p.get("val"))
    return line, para


def _theme_font(master, kind: str) -> str | None:
    try:
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT
        from lxml import etree
        theme = etree.fromstring(master.part.part_related_by(RT.THEME).blob)
    except Exception:
        return None
    tag = "majorFont" if kind == "title" else "minorFont"
    latin = theme.find(f".//a:{tag}/a:latin", NS)
    return latin.get("typeface") if latin is not None else None


def _font_name(chain, master, kind: str) -> str | None:
    for lvl in chain:
        latin = lvl.find("./a:defRPr/a:latin", NS)
        if latin is not None and latin.get("typeface"):
            face = latin.get("typeface")
            if face.startswith("+mj"):
                return _theme_font(master, "title")
            if face.startswith("+mn"):
                return _theme_font(master, "body")
            return face
    return _theme_font(master, kind)


def _v_inset(ph) -> int:
    body_pr = ph._element.find("./p:txBody/a:bodyPr", NS)
    t = b = 45720
    if body_pr is not None:
        t = int(body_pr.get("tIns", t))
        b = int(body_pr.get("bIns", b))
    return t + b


def _master_ph(master, ph_type):
    for ph in master.placeholders:
        t = ph.placeholder_format.type
        if t == ph_type or (_KIND.get(t) and _KIND.get(t) == _KIND.get(ph_type)):
            return ph
    return None


def _font_pt(ph, master, kind: str) -> float:
    size = _lvl1_size(ph._element)
    mph = _master_ph(master, ph.placeholder_format.type)
    if size is None and mph is not None:
        size = _lvl1_size(mph._element)
    if size is None:
        styles = master._element.find("./p:txStyles", NS)
        if styles is not None:
            tag = "p:titleStyle" if kind == "title" else "p:bodyStyle"
            size = _lvl1_size(styles.find(tag, NS))
    return size or _DEFAULT_PT.get(kind, 18.0)


_TEMPLATE_CT = b"presentationml.template.main+xml"
_PRESENTATION_CT = b"presentationml.presentation.main+xml"


def open_presentation(path: Path):
    """Mở .pptx hoặc .potx (template được đổi kiểu nội dung thành bài trình chiếu khi mở)."""
    data = Path(path).read_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as zin:
        ct = zin.read("[Content_Types].xml")
        if _TEMPLATE_CT not in ct:
            return Presentation(io.BytesIO(data))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                blob = zin.read(item.filename)
                if item.filename == "[Content_Types].xml":
                    blob = blob.replace(_TEMPLATE_CT, _PRESENTATION_CT)
                zout.writestr(item, blob)
    buf.seek(0)
    return Presentation(buf)


def read_layouts(path: Path) -> list[LayoutInfo]:
    prs = open_presentation(path)
    master = prs.slide_master
    layouts = []
    for i, layout in enumerate(prs.slide_layouts):
        info = LayoutInfo(index=i, name=layout.name)
        for ph in layout.placeholders:
            t = ph.placeholder_format.type
            if t in _SKIP:
                continue
            kind = _KIND.get(t, "other")
            geo = ph
            if ph.left is None:
                geo = _master_ph(master, t) or ph
            chain = _style_chain(ph, master, kind)
            line, para = _spacing(chain)
            info.placeholders.append(PlaceholderInfo(
                idx=ph.placeholder_format.idx, kind=kind,
                left=geo.left or 0, top=geo.top or 0,
                width=geo.width or 0, height=geo.height or 0,
                font_pt=_font_pt(ph, master, kind), font_name=_font_name(chain, master, kind),
                line_spacing=line, para_space_pt=para, v_inset=_v_inset(ph)))
        layouts.append(info)
    if not any(p.kind == "body" for l in layouts for p in l.placeholders):
        raise TemplateError("Template không có bố cục nào có ô nội dung")
    return layouts


def blank_from_template(path: Path):
    prs = open_presentation(path)
    sld_ids = prs.slides._sldIdLst
    for sld_id in list(sld_ids):
        prs.part.drop_rel(sld_id.rId)
        sld_ids.remove(sld_id)
    return prs

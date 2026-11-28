"""Hình học vùng nội dung; chép ảnh, bảng, nhóm hình (Task 7)."""
from __future__ import annotations

import io
import re

from PIL import Image
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn

from .model import LayoutInfo

EMU_PER_INCH = 914400


def content_area(layout: LayoutInfo, slide_w: int, slide_h: int) -> tuple[int, int, int, int]:
    """Hộp bao các placeholder nội dung; không có thì vùng dưới tiêu đề, lề 0.5 inch."""
    boxes = [p for p in layout.placeholders if p.kind in ("body", "picture", "table", "chart")]
    if boxes:
        l = min(p.left for p in boxes)
        t = min(p.top for p in boxes)
        r = max(p.left + p.width for p in boxes)
        b = max(p.top + p.height for p in boxes)
        return l, t, r - l, b - t
    margin = EMU_PER_INCH // 2
    titles = [p for p in layout.placeholders if p.kind == "title"]
    top = max((p.top + p.height for p in titles), default=margin) + margin // 2
    return margin, top, slide_w - 2 * margin, slide_h - top - margin


def fit_box(src_w: int, src_h: int, area: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Hộp giữ tỉ lệ src, lớn nhất vừa trong area, đặt giữa."""
    l, t, w, h = area
    if src_w <= 0 or src_h <= 0:
        return area
    s = min(w / src_w, h / src_h)
    bw, bh = int(src_w * s), int(src_h * s)
    return l + (w - bw) // 2, t + (h - bh) // 2, bw, bh


def crop_fractions(img_w: int, img_h: int, box_w: int, box_h: int) -> tuple[float, float, float, float]:
    """Crop (trái, trên, phải, dưới) để ảnh lấp đầy khung mà không méo."""
    img_r, box_r = img_w / img_h, box_w / box_h
    if img_r > box_r:  # ảnh rộng hơn: cắt hai bên
        c = (1 - box_r / img_r) / 2
        return c, 0.0, c, 0.0
    c = (1 - img_r / box_r) / 2
    return 0.0, c, 0.0, c


_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


class MediaPlacer:
    """Chép ảnh / bảng / biểu đồ / nhóm hình từ deck nguồn sang slide mới."""

    def __init__(self, source_pres):
        self.src = source_pres

    def _src_slide(self, block):
        no = int(block.id[1:block.id.index("b")])
        return self.src.slides[no - 1]

    def place(self, slide, block, target) -> None:
        if block.kind == "picture" and block.image_blob:
            self._picture(slide, block, target)
        elif block.shape_xml:
            area = target if isinstance(target, tuple) else (target.left, target.top, target.width, target.height)
            self._copy_xml(slide, block, area)

    # --- ảnh ---
    def _picture(self, slide, block, target) -> None:
        try:
            with Image.open(io.BytesIO(block.image_blob)) as im:
                iw, ih = im.size
        except Exception:  # EMF/WMF/...: không đọc được kích thước → chép nguyên khối ảnh gốc
            area = target if isinstance(target, tuple) else (target.left, target.top, target.width, target.height)
            self._copy_xml(slide, block, area)
            return
        if not isinstance(target, tuple) and target.kind == "picture":
            ph = next(p for p in slide.placeholders if p.placeholder_format.idx == target.idx)
            pic = ph.insert_picture(io.BytesIO(block.image_blob))
            cl, ct, cr, cb = crop_fractions(iw, ih, pic.width, pic.height)
            pic.crop_left, pic.crop_top, pic.crop_right, pic.crop_bottom = cl, ct, cr, cb
            return
        area = target if isinstance(target, tuple) else (target.left, target.top, target.width, target.height)
        l, t, w, h = fit_box(iw, ih, area)
        slide.shapes.add_picture(io.BytesIO(block.image_blob), l, t, w, h)

    # --- chép XML ---
    def _copy_xml(self, slide, block, area) -> None:
        el = parse_xml(block.shape_xml)
        _drop_placeholder(el)
        self._remap_rels(slide, self._src_slide(block), el)
        self._renumber_ids(slide, el)
        l, t, w, h = fit_box(block.width, block.height, area)
        if el.tag == qn("p:graphicFrame"):
            scale = w / block.width if block.width else 1
            for col in el.iter(qn("a:gridCol")):
                col.set("w", str(int(int(col.get("w")) * scale)))
            for tr in el.iter(qn("a:tr")):
                tr.set("h", str(int(int(tr.get("h")) * scale)))
        xfrm = _top_xfrm(el)
        if xfrm is not None:
            xfrm.find(qn("a:off")).set("x", str(l))
            xfrm.find(qn("a:off")).set("y", str(t))
            xfrm.find(qn("a:ext")).set("cx", str(w))
            xfrm.find(qn("a:ext")).set("cy", str(h))
        slide.shapes._spTree.insert_element_before(el, "p:extLst")

    def _remap_rels(self, slide, src_slide, el) -> None:
        done: dict[str, str] = {}
        for node in el.iter():
            for attr, rid in list(node.attrib.items()):
                if not attr.startswith("{" + _R_NS + "}"):
                    continue
                if rid in done:
                    node.set(attr, done[rid])
                    continue
                rel = src_slide.part.rels.get(rid)
                if rel is None:
                    continue
                if rel.is_external:  # link ngoài (hyperlink): tạo lại quan hệ ngoài trên slide mới
                    new_rid = slide.part.rels.get_or_add_ext_rel(rel.reltype, rel.target_ref)
                    done[rid] = new_rid
                    node.set(attr, new_rid)
                    continue
                part = rel.target_part
                if "image" in rel.reltype:
                    _, new_rid = slide.part.get_or_add_image_part(io.BytesIO(part.blob))
                else:
                    pkg = slide.part.package
                    part.partname = pkg.next_partname(_partname_template(part.partname))
                    for sub in part.rels.values():
                        if not sub.is_external:
                            sp = sub.target_part
                            sp.partname = pkg.next_partname(_partname_template(sp.partname))
                    new_rid = slide.part.relate_to(part, rel.reltype)
                done[rid] = new_rid
                node.set(attr, new_rid)

    def place_drawing(self, slide, blocks, area) -> None:
        """Chép nhiều khối thành MỘT nhóm hình, giữ vị trí tương đối như slide gốc, co giãn vừa `area`."""
        blocks = sorted(blocks, key=lambda b: b.kind == "text")  # hình trước, chữ đè lên trên
        l0 = min(b.left for b in blocks)
        t0 = min(b.top for b in blocks)
        w0 = max(1, max(b.left + b.width for b in blocks) - l0)
        h0 = max(1, max(b.top + b.height for b in blocks) - t0)
        l, t, w, h = fit_box(w0, h0, area)
        grp = parse_xml(
            '<p:grpSp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<p:nvGrpSpPr><p:cNvPr id="1" name="Bố cục gốc"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            f'<p:grpSpPr><a:xfrm><a:off x="{l}" y="{t}"/><a:ext cx="{w}" cy="{h}"/>'
            f'<a:chOff x="{l0}" y="{t0}"/><a:chExt cx="{w0}" cy="{h0}"/></a:xfrm></p:grpSpPr></p:grpSp>')
        for b in blocks:
            if not b.shape_xml:
                continue
            child = parse_xml(b.shape_xml)
            _drop_placeholder(child, b)
            self._remap_rels(slide, self._src_slide(b), child)
            grp.append(child)
        self._renumber_ids(slide, grp)
        slide.shapes._spTree.insert_element_before(grp, "p:extLst")

    @staticmethod
    def _renumber_ids(slide, el) -> None:
        used = [int(e.get("id")) for e in slide.shapes._spTree.iter(qn("p:cNvPr")) if e.get("id", "").isdigit()]
        nxt = max(used, default=1) + 1
        for c in el.iter(qn("p:cNvPr")):
            c.set("id", str(nxt))
            nxt += 1


def _drop_placeholder(el, block=None) -> None:
    """Hình gốc nằm trong ô placeholder: bỏ dấu <p:ph> để bản chép là hình thường,
    không bị dọn đi cùng các ô thừa và không lấy vị trí của ô trong layout mới."""
    nv = next((c for c in el if c.tag.endswith("}nvGraphicFramePr") or c.tag.endswith("}nvSpPr")
               or c.tag.endswith("}nvPicPr") or c.tag.endswith("}nvGrpSpPr")), None)
    nv_pr = nv.find(qn("p:nvPr")) if nv is not None else None
    ph = nv_pr.find(qn("p:ph")) if nv_pr is not None else None
    if ph is None:
        return
    nv_pr.remove(ph)
    x = str(block.left) if block is not None else "0"
    y = str(block.top) if block is not None else "0"
    cx = str(block.width) if block is not None else "0"
    cy = str(block.height) if block is not None else "0"
    if el.tag == qn("p:graphicFrame"):
        xfrm = el.find(qn("p:xfrm"))
        if xfrm is None:
            xfrm = el.makeelement(qn("p:xfrm"), {})
            xfrm.append(xfrm.makeelement(qn("a:off"), {"x": x, "y": y}))
            xfrm.append(xfrm.makeelement(qn("a:ext"), {"cx": cx, "cy": cy}))
            el.insert(1, xfrm)
        return
    sp_pr = el.find(qn("p:spPr"))
    if sp_pr is not None:
        if sp_pr.find(qn("a:xfrm")) is None:  # vị trí từng lấy từ layout cũ
            xfrm = sp_pr.makeelement(qn("a:xfrm"), {})
            xfrm.append(xfrm.makeelement(qn("a:off"), {"x": x, "y": y}))
            xfrm.append(xfrm.makeelement(qn("a:ext"), {"cx": cx, "cy": cy}))
            sp_pr.insert(0, xfrm)
        if el.tag == qn("p:sp") and sp_pr.find(qn("a:prstGeom")) is None and sp_pr.find(qn("a:custGeom")) is None:
            c_nv_sp = nv.find(qn("p:cNvSpPr")) if nv is not None else None
            if c_nv_sp is not None and c_nv_sp.get("txBox") != "1":
                c_nv_sp.set("txBox", "1")
            geom = sp_pr.makeelement(qn("a:prstGeom"), {"prst": "rect"})
            geom.append(geom.makeelement(qn("a:avLst"), {}))
            sp_pr.append(geom)


def _top_xfrm(el):
    if el.tag == qn("p:graphicFrame"):
        return el.find(qn("p:xfrm"))
    if el.tag == qn("p:grpSp"):
        return el.find(qn("p:grpSpPr")).find(qn("a:xfrm"))
    sp_pr = el.find(qn("p:spPr"))
    return sp_pr.find(qn("a:xfrm")) if sp_pr is not None else None


def _partname_template(partname: str) -> str:
    """'/ppt/charts/chart3.xml' -> '/ppt/charts/chart%d.xml'."""
    return re.sub(r"\d+(?=\.[^.]+$)", "%d", str(partname), count=1)

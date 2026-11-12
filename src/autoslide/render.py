"""Render .pptx ra PDF (LibreOffice) và PDF ra ảnh xem trước (pypdfium2)."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pypdfium2

_WINDOWS_DEFAULT = r"C:\Program Files\LibreOffice\program\soffice.exe"


class RenderError(Exception):
    pass


def find_soffice() -> str | None:
    env = os.environ.get("AUTOSLIDE_SOFFICE")
    if env and Path(env).exists():
        return env
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    return _WINDOWS_DEFAULT if Path(_WINDOWS_DEFAULT).exists() else None


def to_pdf(pptx: Path, out_dir: Path, timeout: int = 180) -> Path:
    soffice = find_soffice()
    if soffice is None:
        raise RenderError("Chưa cài LibreOffice nên không tạo được PDF / ảnh xem trước")
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as profile:
        cmd = [soffice, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless",
               "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx)]
        try:
            subprocess.run(cmd, check=True, timeout=timeout, capture_output=True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            raise RenderError("LibreOffice không chuyển được file sang PDF") from e
    pdf = out_dir / (pptx.stem + ".pdf")
    if not pdf.exists():
        raise RenderError("LibreOffice không tạo ra file PDF")
    return pdf


def _box_pt(sh, k: float) -> tuple[float, float, float, float]:
    return ((sh.left or 0) * k, (sh.top or 0) * k, (sh.width or 0) * k, (sh.height or 0) * k)


def find_overflows(pptx: Path, pdf: Path, tol_pt: float = 3.0) -> list[int]:
    """Số thứ tự (từ 1) các slide có chữ nằm dưới đáy khung chữ chứa nó, tức chữ bị tràn khung.
    Chữ cố định của layout/master (vd. footer hội nghị) không bị tính."""
    from pptx import Presentation
    prs = Presentation(str(pptx))
    doc = pypdfium2.PdfDocument(str(pdf))
    out: list[int] = []
    for i, (slide, page) in enumerate(zip(prs.slides, doc), start=1):
        k = page.get_width() / prs.slide_width  # EMU → pt của PDF
        H = page.get_height()
        texts = [_box_pt(sh, k) for sh in slide.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        static = [_box_pt(sh, k) for src in (slide.slide_layout, slide.slide_layout.slide_master)
                  for sh in src.shapes if not sh.is_placeholder]
        others = [_box_pt(sh, k) for sh in slide.shapes if not sh.has_text_frame]
        boxes = texts + static + others
        tp = page.get_textpage()
        for c in range(tp.count_chars()):
            l, b, r, t = tp.get_charbox(c)
            if r <= l or t <= b:
                continue
            cx, top, bottom = (l + r) / 2, H - t, H - b
            cy = (top + bottom) / 2
            if any(x - 1 <= cx <= x + w + 1 and y - 1 <= cy <= y + h + 1 for x, y, w, h in boxes):
                continue
            if any(x - 2 <= cx <= x + w + 2 and top >= y + h - tol_pt for x, y, w, h in texts):
                out.append(i)
                break
    doc.close()
    return out


def pdf_to_pngs(pdf: Path, out_dir: Path, width_px: int = 1280) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("slide-*.png"):  # xoá ảnh của lần chạy trước
        old.unlink()
    doc = pypdfium2.PdfDocument(str(pdf))
    paths = []
    for i, page in enumerate(doc, start=1):
        scale = width_px / page.get_width()
        path = out_dir / f"slide-{i:02d}.png"
        page.render(scale=scale).to_pil().save(path)
        paths.append(path)
    doc.close()
    return paths

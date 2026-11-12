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

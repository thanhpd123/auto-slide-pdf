"""API cho trang web. Chạy: python -m uvicorn autoslide.web.app:app --port 8000"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from ..envfile import load_env
from ..pipeline import Options
from .jobs import JobStore, LimitError

MAX_MB = int(os.environ.get("AUTOSLIDE_MAX_MB", "200"))
LANGS = {"vi", "en", "fr", "de", "es", "ja", "ko", "zh"}


def _default_store() -> JobStore:
    load_env(Path(__file__).resolve().parents[3] / ".env")
    from ..ai.factory import make_llm

    def factory(ai: str, api_key: str | None):
        return make_llm("claude" if ai == "claude" else "gemini", api_key=api_key if ai == "claude" else None)

    root = Path(os.environ.get("AUTOSLIDE_JOBS_DIR") or Path(tempfile.gettempdir()) / "autoslide-jobs")
    return JobStore(root, factory, workers=int(os.environ.get("AUTOSLIDE_WORKERS", "1")),
                    free_per_day=int(os.environ.get("AUTOSLIDE_FREE_PER_DAY", "5")),
                    free_available=bool(os.environ.get("GEMINI_API_KEY", "").strip()))


def _options(raw: str) -> Options:
    try:
        o = json.loads(raw or "{}")
    except json.JSONDecodeError:
        raise HTTPException(400, "Tuỳ chọn gửi lên không hợp lệ.")
    lang = o.get("target_lang") or None
    if lang is not None and lang not in LANGS:
        raise HTTPException(400, "Ngôn ngữ chưa được hỗ trợ.")
    terms = [t.strip() for t in o.get("keep_terms", []) if isinstance(t, str) and t.strip()][:200]
    return Options(target_lang=lang, keep_terms=terms, add_images=bool(o.get("add_images", True)),
                   export_pdf=bool(o.get("export_pdf", False)), cache_dir=None)


async def _read(f: UploadFile, label: str, exts: tuple[str, ...]) -> tuple[str, bytes]:
    name = f.filename or ""
    if not name.lower().endswith(exts):
        raise HTTPException(400, f"File {label} phải có đuôi {' hoặc '.join(exts)}.")
    data = await f.read(MAX_MB * 1024 * 1024 + 1)
    if len(data) > MAX_MB * 1024 * 1024:
        raise HTTPException(413, f"File {label} lớn hơn {MAX_MB} MB.")
    return name, data


def create_app(store: JobStore | None = None) -> FastAPI:
    app = FastAPI(title="Auto Slide")
    app.state.store = store

    def get_store() -> JobStore:
        if app.state.store is None:
            app.state.store = _default_store()
        return app.state.store

    @app.get("/api/config")
    def config():
        s = get_store()
        return {"free_available": s.free_available, "free_per_day": s.free_per_day,
                "max_mb": MAX_MB, "ttl_hours": s.ttl / 3600}

    @app.post("/api/jobs")
    async def create_job(request: Request, source: UploadFile = File(...), template: UploadFile = File(...),
                         ai: str = Form("free"), options: str = Form("{}"),
                         x_api_key: str | None = Header(None)):
        s = get_store()
        if ai not in ("free", "claude"):
            raise HTTPException(400, "Cách dùng AI không hợp lệ.")
        if ai == "free" and not s.free_available:
            raise HTTPException(503, "Bản miễn phí đang tạm đóng. Hãy dùng key Claude của bạn.")
        key = (x_api_key or "").strip() or None
        if ai == "claude" and not key:
            raise HTTPException(400, "Bạn chưa dán key Claude.")
        opts = _options(options)
        src = await _read(source, "slide cũ", (".pptx",))
        tpl = await _read(template, "template", (".pptx", ".potx"))
        try:
            job = s.create(source=src, template=tpl, options=opts, ai=ai, api_key=key,
                           client=request.client.host if request.client else "?")
        except LimitError as e:
            raise HTTPException(429, str(e))
        return {"id": job.id}

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        job = get_store().get(job_id)
        if job is None:
            raise HTTPException(404, "Không tìm thấy việc này (có thể đã bị xoá sau 24 giờ).")
        return job.public()

    @app.get("/api/jobs/{job_id}/files/{rel:path}")
    def get_file(job_id: str, rel: str):
        p = get_store().file(job_id, rel)
        if p is None:
            raise HTTPException(404, "Không có file này.")
        return FileResponse(p, filename=p.name if p.suffix in (".pptx", ".pdf", ".txt", ".html") else None)

    return app


app = create_app()

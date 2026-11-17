"""Hàng đợi việc làm slide: mỗi việc một thư mục tạm, chạy nền, tự xoá sau một thời gian.
Key AI của người dùng chỉ nằm trong bộ nhớ lúc chạy, không ghi ra đĩa."""
from __future__ import annotations

import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..ai.base import LLM, LLMError
from ..pipeline import InputError, Options, restyle

LLMFactory = Callable[[str, "str | None"], LLM]


class LimitError(Exception):
    pass


@dataclass
class Job:
    id: str
    ai: str
    created: float
    name: str = "slide"  # tên file gốc (không đuôi) để đặt tên file tải về
    status: str = "cho"  # cho | dang-chay | xong | loi
    steps: list[str] = field(default_factory=list)
    error: str | None = None
    result: dict | None = None

    def public(self) -> dict:
        return {"id": self.id, "status": self.status, "steps": list(self.steps),
                "error": self.error, "result": self.result}


class JobStore:
    def __init__(self, root: Path, llm_factory: LLMFactory, *, workers: int = 1, ttl_hours: float = 24,
                 free_per_day: int = 5, free_available: bool = True, clock: Callable[[], float] = time.time):
        self.root = Path(root)
        shutil.rmtree(self.root, ignore_errors=True)  # việc của lần chạy trước không còn ai theo dõi: xoá
        self.root.mkdir(parents=True, exist_ok=True)
        self.llm_factory = llm_factory
        self.ttl = ttl_hours * 3600
        self.free_per_day = free_per_day
        self.free_available = free_available
        self.clock = clock
        self.jobs: dict[str, Job] = {}
        self.free_uses: dict[str, list[float]] = {}
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=workers)

    def create(self, *, source: tuple[str, bytes], template: tuple[str, bytes], options: Options,
               ai: str, api_key: str | None, client: str) -> Job:
        self.cleanup()
        now = self.clock()
        with self.lock:
            if ai == "free":
                uses = [t for t in self.free_uses.get(client, []) if now - t < 86400]
                if len(uses) >= self.free_per_day:
                    raise LimitError(f"Bản miễn phí cho tối đa {self.free_per_day} lần mỗi ngày. "
                                     "Hãy quay lại ngày mai, hoặc dùng key Claude của bạn.")
                self.free_uses[client] = uses + [now]
            job = Job(id=uuid.uuid4().hex[:16], ai=ai, created=now, name=Path(source[0]).stem[:120] or "slide")
            self.jobs[job.id] = job
        d = self.root / job.id
        (d / "vao").mkdir(parents=True)
        src = d / "vao" / ("slide-cu" + Path(source[0]).suffix.lower())
        tpl = d / "vao" / ("template" + Path(template[0]).suffix.lower())
        src.write_bytes(source[1])
        tpl.write_bytes(template[1])
        self.pool.submit(self._run, job, src, tpl, options, api_key)
        return job

    def _run(self, job: Job, src: Path, tpl: Path, options: Options, api_key: str | None) -> None:
        job.status = "dang-chay"
        try:
            llm = self.llm_factory(job.ai, api_key)
            del api_key
            res = restyle(src, tpl, self.root / job.id / "ra", llm, options, progress=job.steps.append)
            job.result = self._result(job.id, res) | {"name": job.name}
            job.status = "xong"
        except (InputError, LLMError) as e:
            job.error, job.status = str(e), "loi"
        except Exception:  # noqa: BLE001 — không lộ chi tiết kỹ thuật cho người dùng
            job.error, job.status = "Có lỗi không mong muốn khi làm slide. Hãy thử lại hoặc đổi template.", "loi"

    def _result(self, job_id: str, res) -> dict:
        out = self.root / job_id / "ra"

        def url(p):
            return f"/api/jobs/{job_id}/files/{p.relative_to(out).as_posix()}" if p else None

        r = res.report
        return {
            "pptx": url(res.pptx), "pdf": url(res.pdf), "credits": url(res.credits),
            "bilingual": url(res.bilingual), "report_file": url(out / "report.txt"),
            "previews": [url(p) for p in res.previews],
            "report": r.to_vietnamese(),
            "text_ok": None if r.text_check is None else not (r.text_check.missing or r.text_check.extra),
            "split": r.split, "flagged": r.flagged, "fallback_slides": r.fallback_slides,
            "slide_count": len(r.layouts),
        }

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def file(self, job_id: str, rel: str) -> Path | None:
        if job_id not in self.jobs:
            return None
        base = (self.root / job_id / "ra").resolve()
        p = (base / rel).resolve()
        if not p.is_relative_to(base) or not p.is_file():
            return None
        return p

    def cleanup(self) -> None:
        now = self.clock()
        with self.lock:
            old = [j for j in self.jobs.values() if now - j.created > self.ttl and j.status in ("xong", "loi")]
            for j in old:
                del self.jobs[j.id]
        for j in old:
            shutil.rmtree(self.root / j.id, ignore_errors=True)

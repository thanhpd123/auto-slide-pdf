"""Lệnh: python -m autoslide restyle --source CU.pptx --template MAU.pptx --out THU_MUC --ai gemini"""
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

from .ai.base import LLMError
from .ai.factory import make_llm
from .envfile import load_env
from .pipeline import InputError, Options, check_inputs, restyle


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="autoslide", description="Làm đẹp slide cũ theo template mới")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("restyle", help="Đổ nội dung slide cũ sang template mới")
    r.add_argument("--source", required=True, type=Path, help="file .pptx cũ")
    r.add_argument("--template", required=True, type=Path, help="file template .pptx/.potx")
    r.add_argument("--out", required=True, type=Path, help="thư mục kết quả")
    r.add_argument("--ai", choices=["gemini", "claude"], default="gemini")
    r.add_argument("--model", default=None,
                   help="tên model (vd: gemma-4-31b-it, gemini-flash-latest, claude-opus-5-5, claude-sonnet-5-5)")
    r.add_argument("--lang", default=None, help="dịch sang ngôn ngữ này (vd: en, vi); bỏ trống = giữ nguyên")
    r.add_argument("--keep-term", action="append", default=[], help="thuật ngữ không dịch (lặp lại được)")
    r.add_argument("--no-images", action="store_true", help="không tự thêm ảnh minh hoạ")
    r.add_argument("--pdf", action="store_true", help="xuất thêm PDF")
    r.add_argument("--workers", type=int, default=3, help="số slide gửi AI cùng lúc (mặc định 3)")
    r.add_argument("--no-cache", action="store_true", help="không dùng/lưu kết quả AI của lần chạy trước")
    args = ap.parse_args(argv)
    load_env(Path.cwd() / ".env")

    try:
        check_inputs(args.source, args.template)
        llm = make_llm(args.ai, model=args.model)
        res = restyle(args.source, args.template, args.out, llm,
                      Options(target_lang=args.lang, keep_terms=args.keep_term,
                              add_images=not args.no_images, export_pdf=args.pdf,
                              workers=args.workers, **({"cache_dir": None} if args.no_cache else {})),
                      progress=lambda m: print(m, flush=True))
    except (InputError, LLMError) as e:
        print(f"Lỗi: {e}", file=sys.stderr)
        return 1
    except Exception:
        log = args.out / "loi.log"
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(traceback.format_exc(), encoding="utf-8")
            where = f" Chi tiết đã ghi vào {log}."
        except OSError:
            where = ""
        print(f"Lỗi không mong đợi — phần mềm chưa xử lý được trường hợp này.{where}", file=sys.stderr)
        return 1
    print()
    print(res.report.to_vietnamese())
    print(f"File kết quả: {res.pptx}")
    if res.report.text_check is not None and not res.report.text_check.ok:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

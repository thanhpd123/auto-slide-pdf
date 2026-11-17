"""Nghiệm thu trên máy. Mặc định KHÔNG gọi AI (luật dự phòng) nên không gửi dữ liệu đi đâu.

  python scripts/accept_local.py --source CU.pptx --template MAU.pptx --out THU_MUC_NGOAI_REPO
  python scripts/accept_local.py --synthetic --out THU_MUC [--ai gemini]   # bộ slide tự sinh

Chỉ dùng --ai với slide thật khi chủ dự án đã đồng ý gửi dữ liệu.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from autoslide.ai.fake import FakeLLM  # noqa: E402
from autoslide.envfile import load_env  # noqa: E402
from autoslide.pipeline import Options, restyle  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", type=Path)
    ap.add_argument("--template", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--synthetic", action="store_true", help="dùng bộ slide + template tự sinh")
    ap.add_argument("--ai", choices=["gemini", "claude"], default=None, help="bỏ trống = không gọi AI")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.synthetic:
        from fixtures_builder import make_old_deck, make_template
        a.source = make_old_deck(a.out / "slide-cu-demo.pptx")
        a.template = make_template(a.out / "template-demo.pptx")
    if not (a.source and a.template):
        ap.error("cần --source và --template, hoặc --synthetic")
    if a.ai:
        load_env(ROOT / ".env")
        from autoslide.ai.factory import make_llm
        llm = make_llm(a.ai)
    else:
        llm = FakeLLM([])
    digest = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    before = (digest(a.source), digest(a.template))
    res = restyle(a.source, a.template, a.out, llm, Options(add_images=False, cache_dir=None),
                  progress=lambda m: print(m, flush=True))
    assert (digest(a.source), digest(a.template)) == before, "FILE GỐC BỊ SỬA"
    r = res.report
    from pptx import Presentation
    print("kiểm tra chữ:", "ĐẠT" if r.text_check.ok else f"CHƯA ĐẠT {r.text_check}")
    print("số slide ra:", len(Presentation(res.pptx).slides), "| slide bị chia:", len(r.split))
    print("bố cục:", Counter(n for _, n in r.layouts).most_common())
    print("cần xem lại:", Counter(m.split(" — ")[0][:50] for _, m in r.flagged).most_common())
    print("kết quả:", res.pptx)
    return 0 if r.text_check.ok else 2


if __name__ == "__main__":
    sys.exit(main())

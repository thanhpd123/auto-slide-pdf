"""Đọc file .env đơn giản (KEY=VALUE). Không ghi đè biến môi trường đã có."""
from __future__ import annotations

import os
from pathlib import Path


def load_env(path: Path) -> None:
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (x.strip() for x in line.split("=", 1))
        value = value.strip("\"'")
        if key and value and key not in os.environ:
            os.environ[key] = value

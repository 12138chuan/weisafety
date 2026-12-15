"""启动器：读环境变量/命令行参数后交给 main.main()

用法：
  python backend/launcher.py --port 8080
  或直接 python backend/main.py
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import main  # noqa: E402
from config import settings  # noqa: E402


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="胃安 · 在线问诊服务（Python）")
    p.add_argument("--host", default=settings.HOST)
    p.add_argument("--port", type=int, default=settings.PORT)
    return p.parse_args()


if __name__ == "__main__":
    args = parse_args()
    settings.HOST = args.host
    settings.PORT = args.port
    os.environ.setdefault("CLINIC_HOST", args.host)
    main.main()

"""胃安 · 在线问诊服务（Python 后端）配置

结构参考 medical-thyroid-ai-desktop 的 backend/config.py：
所有可变项集中在这里，支持 .env / 环境变量覆盖。
"""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
ROOT = BACKEND_DIR.parent


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


class Settings:
    # ---- 监听 ----
    HOST = _env("CLINIC_HOST", "0.0.0.0")
    PORT = _env_int("CLINIC_PORT", 8080)
    HTTPS_PORT = _env_int("CLINIC_HTTPS_PORT", 8443)
    # Node 版的 make-cert.ps1 会同时导出 cert.pem + key.pem（Python ssl 只认 PEM）
    CERT_PEM = Path(_env("CLINIC_CERT_PEM", str(ROOT / "server" / "cert" / "cert.pem")))
    KEY_PEM = Path(_env("CLINIC_KEY_PEM", str(ROOT / "server" / "cert" / "key.pem")))

    # ---- 数据 ----
    DATA_DIR = Path(_env("CLINIC_DATA_DIR", str(BACKEND_DIR / "data")))
    DB_PATH = DATA_DIR / "clinic.db"

    # ---- 页面目录 ----
    # 项目里的开发布局：胃安/胃安_用户端... 和 胃安/胃安_医生端...
    # 部署布局：doctor 仓库根目录就是医生端站点，病人端在同级 patient/ 或另一个仓库
    PATIENT_DIR = Path(_env("CLINIC_PATIENT_DIR", str(ROOT / "胃安_用户端_v5.9_A_全高德")))
    DOCTOR_DIR = Path(_env("CLINIC_DOCTOR_DIR", str(ROOT / "胃安_医生端_v1")))

    # ---- ICE / TURN ----
    ICE_FILE = Path(_env("CLINIC_ICE_FILE", str(ROOT / "server" / "ice.json")))

    # ---- 病例集 ----
    DOCX_PATH = Path(_env("CLINIC_DOCX", str(BACKEND_DIR / "tests" / "病例集.docx")))
    CASES_JSONL = Path(_env("CLINIC_CASES_JSONL", str(BACKEND_DIR / "tests" / "cases.jsonl")))

    @classmethod
    def ensure_dirs(cls) -> None:
        cls.DATA_DIR.mkdir(parents=True, exist_ok=True)
        cls.CASES_JSONL.parent.mkdir(parents=True, exist_ok=True)


settings = Settings()

"""SQLite 存储：订单 / 病例集 / 导入的文档

为什么用 sqlite3：标准库自带，零安装，单文件，方便答辩时展示“数据真的落库了”。
订单在内存里也有一份（广播用），每次变更写穿到数据库。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any, Iterable

from config import settings

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    room          TEXT PRIMARY KEY,
    id            TEXT,
    status        TEXT,
    paid          INTEGER DEFAULT 0,
    price         INTEGER DEFAULT 0,
    patient_online INTEGER DEFAULT 0,
    doctor_online  INTEGER DEFAULT 0,
    accepted_by   TEXT,
    created_at    INTEGER,
    updated_at    INTEGER,
    payload       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);

CREATE TABLE IF NOT EXISTS cases (
    case_id           TEXT PRIMARY KEY,
    kind              TEXT NOT NULL,            -- demo | test
    title             TEXT,
    text              TEXT,                     -- 症状描述
    expected_route    TEXT,                     -- green | amber | red
    expected_severity TEXT,                     -- 期望紧急度
    source            TEXT,
    payload           TEXT,                     -- demo 病例的完整订单结构
    created_at        TEXT
);
CREATE INDEX IF NOT EXISTS idx_cases_kind ON cases(kind);

CREATE TABLE IF NOT EXISTS documents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT,
    source_path TEXT,
    sha256      TEXT,
    paragraphs  INTEGER,
    chars       INTEGER,
    text        TEXT,
    imported_at TEXT
);
"""


def _connect() -> sqlite3.Connection:
    settings.ensure_dirs()
    conn = sqlite3.connect(str(settings.DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _lock, _connect() as conn:
        conn.executescript(SCHEMA)


# ---------------- 订单 ----------------

def load_orders() -> dict[str, dict]:
    out: dict[str, dict] = {}
    with _lock, _connect() as conn:
        for row in conn.execute("SELECT payload FROM orders"):
            try:
                order = json.loads(row["payload"])
            except Exception:
                continue
            if order.get("room"):
                out[str(order["room"])] = order
    return out


def save_order(order: dict) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            """INSERT INTO orders (room, id, status, paid, price, patient_online, doctor_online,
                                   accepted_by, created_at, updated_at, payload)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(room) DO UPDATE SET
                 id=excluded.id, status=excluded.status, paid=excluded.paid, price=excluded.price,
                 patient_online=excluded.patient_online, doctor_online=excluded.doctor_online,
                 accepted_by=excluded.accepted_by, created_at=excluded.created_at,
                 updated_at=excluded.updated_at, payload=excluded.payload""",
            (
                order.get("room"), order.get("id"), order.get("status"),
                1 if order.get("paid") else 0, int(order.get("price") or 0),
                1 if order.get("patientOnline") else 0, 1 if order.get("doctorOnline") else 0,
                order.get("acceptedBy") or "", int(order.get("createdAt") or 0),
                int(order.get("updatedAt") or 0),
                json.dumps(order, ensure_ascii=False, separators=(",", ":")),
            ),
        )


def delete_order(room: str) -> None:
    with _lock, _connect() as conn:
        conn.execute("DELETE FROM orders WHERE room = ?", (room,))


# ---------------- 病例集 ----------------

def replace_cases(kind: str, rows: Iterable[dict]) -> int:
    rows = list(rows)
    with _lock, _connect() as conn:
        conn.execute("DELETE FROM cases WHERE kind = ?", (kind,))
        conn.executemany(
            """INSERT OR REPLACE INTO cases
               (case_id, kind, title, text, expected_route, expected_severity, source, payload, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r.get("case_id"), kind, r.get("title") or "", r.get("text") or "",
                    r.get("expected_route") or "", r.get("expected_severity") or "",
                    r.get("source") or "",
                    json.dumps(r.get("payload"), ensure_ascii=False) if r.get("payload") else None,
                    time.strftime("%Y-%m-%d %H:%M:%S"),
                )
                for r in rows
            ],
        )
    return len(rows)


def list_cases(kind: str | None = None) -> list[dict]:
    sql = "SELECT * FROM cases"
    args: tuple[Any, ...] = ()
    if kind:
        sql += " WHERE kind = ?"
        args = (kind,)
    sql += " ORDER BY case_id"
    with _lock, _connect() as conn:
        out = []
        for row in conn.execute(sql, args):
            item = dict(row)
            if item.get("payload"):
                try:
                    item["payload"] = json.loads(item["payload"])
                except Exception:
                    item["payload"] = None
            out.append(item)
    return out


def case_stats() -> dict:
    with _lock, _connect() as conn:
        total = conn.execute("SELECT COUNT(*) c FROM cases").fetchone()["c"]
        by_kind = {r["kind"]: r["c"] for r in conn.execute("SELECT kind, COUNT(*) c FROM cases GROUP BY kind")}
        by_route = {r["expected_route"] or "?": r["c"] for r in
                    conn.execute("SELECT expected_route, COUNT(*) c FROM cases GROUP BY expected_route")}
    return {"total": total, "by_kind": by_kind, "by_route": by_route}


# ---------------- 文档 ----------------

def save_document(title: str, source_path: str, sha256: str, paragraphs: int, chars: int, text: str) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            "INSERT INTO documents (title, source_path, sha256, paragraphs, chars, text, imported_at) VALUES (?,?,?,?,?,?,?)",
            (title, source_path, sha256, paragraphs, chars, text, time.strftime("%Y-%m-%d %H:%M:%S")),
        )


def list_documents(with_text: bool = False) -> list[dict]:
    cols = "id, title, source_path, sha256, paragraphs, chars, imported_at" + (", text" if with_text else "")
    with _lock, _connect() as conn:
        return [dict(r) for r in conn.execute(f"SELECT {cols} FROM documents ORDER BY id DESC")]

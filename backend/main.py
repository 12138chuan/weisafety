"""胃安 · 在线问诊服务（Python 后端，零第三方依赖）

和原来 Node 版 `server/server.js` 完全同一套协议：
  - 静态托管：患者端 /  医生端 /doctor/
  - WebSocket /ws：候诊队列 + WebRTC 信令
  - 订单写 SQLite（backend/data/clinic.db）
  - 病例集：docx → cases.jsonl → SQLite

结构参考 medical-thyroid-ai-desktop 的 backend：
  config.py 配置 / db.py 存储 / importer.py 数据导入 / main.py 服务入口 / launcher.py 启动器

启动：
  python backend/main.py            # 或双击 启动问诊服务_Python.bat
"""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import secrets
import socket
import ssl
import struct
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from config import ROOT, settings
import db
import importer

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
WS_MAX_FRAME = 4 * 1024 * 1024
ACTIVE = {"waiting", "accepted", "live"}

# 患者端「在线医生」的医生列表：由后端下发，前端只负责渲染
DOCTORS = [
    {"id": "wang", "name": "王海宁", "title": "主治医师", "tier": "普通门诊", "price": 99, "minutes": 15,
     "tags": "胃炎 · 反酸 · 幽门螺杆菌", "note": "适合常见胃部不适、复查开药", "color": "#2f5a4a"},
    {"id": "li", "name": "李静", "title": "副主任医师", "tier": "专家门诊", "price": 199, "minutes": 20,
     "tags": "反复腹胀 · 胃镜报告解读", "note": "适合反复反酸、胀气、报告解读", "color": "#8a5a16"},
    {"id": "chen", "name": "陈立", "title": "主任医师", "tier": "知名专家", "price": 399, "minutes": 20,
     "tags": "久治不愈 · 中西医结合", "note": "适合久治不愈、需要明确方案", "color": "#6b3f63"},
]


def day_slots(day: int) -> list[dict]:
    """门诊时段：上午 9:00–11:40、下午 14:00–17:20，20 分钟一档，和前端算法一致。"""
    now = datetime.now()
    base = now + timedelta(days=day)
    date_str = base.strftime("%Y-%m-%d")
    out = []
    for sh, sm, eh, em in ((9, 0, 11, 40), (14, 0, 17, 20)):
        t = sh * 60 + sm
        end = eh * 60 + em
        while t + 20 <= end:
            h, m = divmod(t, 60)
            past = day == 0 and t <= now.hour * 60 + now.minute + 40
            h2, m2 = divmod(t + 20, 60)
            out.append({
                "value": f"{h:02d}:{m:02d}",
                "label": f"{h:02d}:{m:02d}–{h2:02d}:{m2:02d}",
                "date": date_str,
                "past": past,
            })
            t += 20
    return out

# 8443 上有没有真的跑起 HTTPS（由 main() 设置）
HTTPS_ACTIVE = False


_TRIAGE_ENGINE = None


def _triage_engine():
    """复用患者端后端的 triage_engine.py；部署时没有这个目录就返回 None。"""
    global _TRIAGE_ENGINE
    if _TRIAGE_ENGINE is None:
        try:
            import sys
            here = Path(__file__).resolve().parent
            # 部署形态：triage_engine.py 就在 backend/ 里（自包含）
            sys.path.insert(0, str(here))
            # 开发形态：在 patient_backend/ 里
            sys.path.insert(0, str(ROOT / "patient_backend"))
            from triage_engine import analyze
            _TRIAGE_ENGINE = analyze
        except Exception:
            _TRIAGE_ENGINE = False
    return _TRIAGE_ENGINE or None


def now_ms() -> int:
    return int(time.time() * 1000)


def log(*args) -> None:
    print(*args, flush=True)


# =========================================================
# 1. 站点目录
# =========================================================
def _dir(p: Path | None) -> Path | None:
    if p and Path(p).is_dir():
        return Path(p)
    return None


def resolve_sites() -> tuple[Path | None, Path | None, bool]:
    """返回 (患者端目录, 医生端目录, 医生端是否挂在根路径)。

    开发布局：胃安/胃安_用户端... + 胃安/胃安_医生端...
    部署布局：doctor 仓库根目录就是医生端站点（有 index.html）
    """
    doctor = _dir(settings.DOCTOR_DIR)
    patient = _dir(settings.PATIENT_DIR)
    if doctor is None and (ROOT / "index.html").exists():
        doctor = ROOT
    if patient is None:
        cand = ROOT / "patient"
        patient = cand if cand.is_dir() else None
    doctor_at_root = doctor is not None and doctor.resolve() == ROOT.resolve()
    return patient, doctor, doctor_at_root


# =========================================================
# 2. Hub：客户端 / 房间 / 订单
# =========================================================
class Client:
    def __init__(self, sock: socket.socket, wfile, hub: "Hub"):
        self.sock = sock
        self.wfile = wfile
        self.hub = hub
        self.id = secrets.token_hex(6)
        self.role: str | None = None
        self.name = ""
        self.room: str | None = None
        self.alive = True
        self.closed = False
        self._wlock = threading.Lock()

    # ---- 帧 ----
    def send_raw(self, opcode: int, payload: bytes = b"") -> None:
        if self.closed:
            return
        header = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header.append(n)
        elif n < 65536:
            header.append(126)
            header += struct.pack(">H", n)
        else:
            header.append(127)
            header += struct.pack(">Q", n)
        try:
            with self._wlock:
                self.wfile.write(bytes(header) + payload)
                self.wfile.flush()
        except Exception:
            self.closed = True

    def send(self, obj: dict) -> None:
        self.send_raw(0x1, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


class Hub:
    def __init__(self):
        self.lock = threading.RLock()
        self.clients: list[Client] = []
        self.orders: dict[str, dict] = {}
        self.rooms: dict[str, list[Client]] = {}
        self.public_ip = ""
        self.started_at = time.time()
        self._save_timer: threading.Timer | None = None
        db.init_db()
        self.orders = db.load_orders()
        seeded = importer.seed()
        log(f"[db] {settings.DB_PATH}  订单 {len(self.orders)} 条")
        if seeded.get("document"):
            d = seeded["document"]
            log(f"[病例集] 已导入《{d['title']}》：{d['paragraphs']} 段 / {d['chars']} 字")
        log(f"[病例集] 测试病例 {seeded['cases']} 条 → {seeded['jsonl']}")

    # ---- 基础 ----
    def doctors(self) -> list[Client]:
        return [c for c in self.clients if c.role == "doctor"]

    def add(self, c: Client) -> None:
        with self.lock:
            self.clients.append(c)

    def drop(self, c: Client) -> None:
        with self.lock:
            if c not in self.clients:
                return
            was_doctor = c.role == "doctor"
            self.clients.remove(c)
            c.closed = True
            self.leave_room(c)
            self.broadcast_queue()
            if was_doctor:
                self.broadcast_presence()

    def persist(self, order: dict) -> None:
        order["updatedAt"] = now_ms()
        db.save_order(order)

    # ---- 订单 ----
    def new_room(self) -> str:
        for _ in range(200):
            code = str(secrets.randbelow(900000) + 100000)
            if code not in self.orders:
                return code
        return str(secrets.randbelow(900000) + 100000)

    def stats(self) -> dict:
        day_start = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
        done_today = paid_today = waiting = 0
        for o in self.orders.values():
            if o.get("status") == "done" and int(o.get("endedAt") or 0) >= day_start:
                done_today += 1
                paid_today += int(o.get("price") or 0)
            if o.get("status") == "waiting":
                waiting += 1
        return {"doneToday": done_today, "paidToday": paid_today, "waiting": waiting, "total": len(self.orders)}

    def public_order(self, order: dict, role: str = "doctor", token: str | None = None) -> dict:
        copy = json.loads(json.dumps(order))
        copy.pop("token", None)
        copy["mine"] = bool(role == "patient" and token and token == order.get("token"))
        if copy["mine"]:
            copy["token"] = order["token"]
        return copy

    def queue(self) -> dict:
        orders = [o for o in self.orders.values() if o.get("status") in ACTIVE]
        orders.sort(key=lambda o: int(o.get("createdAt") or 0), reverse=True)
        return {
            "t": "queue",
            "orders": [self.public_order(o) for o in orders],
            "stats": self.stats(),
            "at": now_ms(),
        }

    def broadcast_queue(self) -> None:
        snap = self.queue()
        for c in self.doctors():
            c.send(snap)

    def broadcast_presence(self) -> None:
        n = len(self.doctors())
        for c in list(self.clients):
            if c.role == "patient":
                c.send({"t": "presence", "doctors": n})

    # ---- 房间 ----
    def join_room(self, c: Client, room: str) -> None:
        room = str(room or "")
        if not room:
            return
        with self.lock:
            if c.room and c.room != room:
                self.leave_room(c)
            c.room = room
            members = self.rooms.setdefault(room, [])
            others = [x for x in members if x is not c]
            if c not in members:
                members.append(c)
            for o in others:
                o.send({"t": "peer", "event": "join", "role": c.role, "name": c.name})
            c.send({"t": "room", "room": room, "peers": [o.role for o in others]})

    def leave_room(self, c: Client) -> None:
        room = c.room
        if not room:
            return
        c.room = None
        members = self.rooms.get(room)
        if not members:
            return
        if c in members:
            members.remove(c)
        if not members:
            self.rooms.pop(room, None)
        for o in list(members):
            o.send({"t": "peer", "event": "left", "role": c.role, "name": c.name})

    def room_members(self, room: str) -> list[Client]:
        return list(self.rooms.get(room) or [])

    # ---- 消息 ----
    def on_message(self, c: Client, msg: dict) -> None:
        t = msg.get("t")
        if t == "hello":
            with self.lock:
                c.role = "doctor" if msg.get("role") == "doctor" else "patient"
                c.name = str(msg.get("name") or "")[:24]
                c.send({"t": "hello-ok", "clientId": c.id, "role": c.role, "serverTime": now_ms()})
                if c.role == "doctor":
                    c.send(self.queue())
                    self.broadcast_presence()
                    return
                c.send({"t": "presence", "doctors": len(self.doctors())})
                room = str(msg.get("room") or "")[:12]
                order = self.orders.get(room)
                if order and msg.get("token") and msg["token"] == order.get("token"):
                    order["patientOnline"] = True
                    self.persist(order)
                    c.send({"t": "resumed", "order": self.public_order(order, "patient", order["token"])})
                    if order.get("status") in ("accepted", "live"):
                        self.join_room(c, room)
                        c.send({"t": "order", "order": self.public_order(order, "patient", order["token"])})
                    self.broadcast_queue()
            return

        if t == "book":
            if c.role != "patient":
                return
            payload = msg.get("order") or {}
            with self.lock:
                room = self.new_room()
                order = {
                    "id": "live-" + room,
                    "room": room,
                    "token": secrets.token_hex(12),
                    "status": "waiting",
                    "paid": True,
                    "price": int(payload.get("price") or 0),
                    "tier": payload.get("tier") or {"name": "普通门诊", "title": "主治医师", "minutes": 15},
                    "doctor": payload.get("doctor") or {"name": "王海宁", "title": "主治医师", "dept": "消化内科"},
                    "slot": payload.get("slot") or {"label": "尽快安排", "start": ""},
                    "patient": payload.get("patient") or {"name": "患者"},
                    "case": payload.get("case"),
                    "createdAt": now_ms(),
                    "updatedAt": now_ms(),
                    "patientOnline": True,
                    "doctorOnline": False,
                    "acceptedBy": "",
                    "refunded": False,
                }
                self.orders[room] = order
                db.save_order(order)
                c.send({"t": "booked", "order": self.public_order(order, "patient", order["token"])})
                self.join_room(c, room)
                self.broadcast_queue()
                log(f"[book] 诊室 {room} · {order['doctor'].get('name')} · ¥{order['price']} · 已支付")
            return

        if t == "resume":
            room = str(msg.get("room") or "")
            order = self.orders.get(room)
            if not order or msg.get("token") != order.get("token"):
                c.send({"t": "resume-fail", "room": room, "reason": "not-found" if not order else "token"})
                return
            if c.role == "patient" and order:
                with self.lock:
                    order["patientOnline"] = True
                    self.persist(order)
                    self.join_room(c, order["room"])
                    c.send({"t": "resumed", "order": self.public_order(order, "patient", order["token"])})
                    self.broadcast_queue()
            return

        if t == "accept":
            if c.role != "doctor":
                return
            room = str(msg.get("room") or "")
            # 检查 + 锁单必须在同一个锁里，否则两个医生同时点会重复接诊
            with self.lock:
                order = self.orders.get(room)
                if not order:
                    c.send({"t": "error", "code": "not-found", "room": room})
                    return
                if order.get("status") in ("done", "cancelled"):
                    c.send({"t": "error", "code": "closed", "room": room})
                    return
                if order.get("acceptedBy") and order.get("doctorClient") not in (None, c.id):
                    c.send({"t": "error", "code": "taken", "room": room, "by": order.get("acceptedBy")})
                    return
                order["status"] = "accepted"
                order["acceptedBy"] = c.name or "值班医生"
                order["doctorClient"] = c.id
                order["acceptedAt"] = order.get("acceptedAt") or now_ms()
                self.persist(order)
                self.join_room(c, room)
                c.send({"t": "accepted", "order": self.public_order(order)})
                for m in self.room_members(room):
                    if m is c:
                        continue
                    m.send({"t": "order", "order": self.public_order(order, m.role or "doctor",
                                                                      order["token"] if m.role == "patient" else "")})
                self.broadcast_queue()
                log(f"[accept] 诊室 {room} 由 {order['acceptedBy']} 接诊")
            return

        if t == "enter":
            room = str(msg.get("room") or "")
            if not room:
                return
            order = self.orders.get(room)
            self.join_room(c, room)
            if order and c.role == "doctor":
                c.send({"t": "order", "order": self.public_order(order)})
            if order and c.role == "patient":
                if msg.get("token") != order.get("token"):
                    c.send({"t": "error", "code": "token", "room": room})
                    return
                order["patientOnline"] = True
                self.persist(order)
                c.send({"t": "order", "order": self.public_order(order, "patient", order["token"])})
                # 患者从底部入口重新进来：提醒值班医生一声
                if msg.get("rejoin"):
                    case = order.get("case") or {}
                    patient = case.get("patient") or order.get("patient") or {}
                    name = patient.get("name") or "患者"
                    for d in self.doctors():
                        d.send({"t": "patient-back", "room": room, "name": name,
                                "status": order.get("status")})
                    log(f"[rejoin] 患者 {name} 回到诊室 {room}")
            self.broadcast_queue()
            return

        if t == "signal":
            room = str(msg.get("room") or c.room or "")
            for m in self.room_members(room):
                if m is c or m.role == c.role:
                    continue
                m.send({"t": "signal", "from": c.role, "data": msg.get("data")})
            return

        if t == "leave":
            # 患者挂断/离开页面：订单保留，只通知医生
            room = str(msg.get("room") or "")
            if c.role == "patient":
                for m in self.room_members(room):
                    if m is not c:
                        m.send({"t": "peer", "event": "left", "role": "patient"})
            return

        if t == "live":
            order = self.orders.get(str(msg.get("room") or ""))
            if order and order.get("status") != "done":
                with self.lock:
                    order["status"] = "live"
                    self.persist(order)
                    self.broadcast_queue()
            return

        if t == "end":
            # 只有医生确认结束才算结束；患者挂断走 leave
            if c.role != "doctor":
                return
            room = str(msg.get("room") or "")
            order = self.orders.get(room)
            if order and order.get("status") != "cancelled":
                with self.lock:
                    order["status"] = "done"
                    order["endedAt"] = now_ms()
                    order["endedBy"] = c.role
                    order["patientOnline"] = False
                    self.persist(order)
                    for m in self.room_members(room):
                        m.send({"t": "order", "order": self.public_order(
                            order, m.role or "doctor", order["token"] if m.role == "patient" else "")})
                    self.broadcast_queue()
                    log(f"[end] 诊室 {room} 完成")
            return

        if t == "cancel":
            room = str(msg.get("room") or "")
            order = self.orders.get(room)
            if not order:
                return
            if c.role == "patient" and msg.get("token") != order.get("token"):
                return
            if order.get("status") == "done":
                return
            # 医生接诊后不再由患者单方面取消（只能医生结束）
            if c.role == "patient" and order.get("status") != "waiting":
                return
            with self.lock:
                order["status"] = "cancelled"
                order["refunded"] = True
                order["endedAt"] = now_ms()
                order["patientOnline"] = False
                self.persist(order)
                for m in self.room_members(room):
                    m.send({"t": "order", "order": self.public_order(
                        order, m.role or "doctor", order["token"] if m.role == "patient" else "")})
                self.broadcast_queue()
            return

        if t == "ping":
            c.send({"t": "pong", "at": now_ms()})
            return


# =========================================================
# 3. WebSocket 连接处理
# =========================================================
def _read_exact(rfile, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = rfile.read(n - len(buf))
        if not chunk:
            raise ConnectionError("socket closed")
        buf += chunk
    return buf


def ws_session(hub: Hub, sock: socket.socket, rfile, wfile) -> None:
    client = Client(sock, wfile, hub)
    hub.add(client)
    fragments: list[bytes] = []
    frag_opcode = 0
    try:
        sock.settimeout(120)
        while not client.closed:
            head = _read_exact(rfile, 2)
            b0, b1 = head[0], head[1]
            fin = bool(b0 & 0x80)
            opcode = b0 & 0x0F
            masked = bool(b1 & 0x80)
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack(">H", _read_exact(rfile, 2))[0]
            elif length == 127:
                length = struct.unpack(">Q", _read_exact(rfile, 8))[0]
            if length > WS_MAX_FRAME:
                break
            mask = _read_exact(rfile, 4) if masked else b""
            payload = _read_exact(rfile, length) if length else b""
            if masked and payload:
                payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
            client.alive = True

            if opcode == 0x8:
                break
            if opcode == 0x9:
                client.send_raw(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode in (0x1, 0x2):
                if not fin:
                    fragments = [payload]
                    frag_opcode = opcode
                    continue
                text = payload
            elif opcode == 0x0:
                fragments.append(payload)
                if not fin:
                    continue
                text = b"".join(fragments)
                opcode = frag_opcode or 0x1
                fragments = []
            else:
                continue
            try:
                msg = json.loads(text.decode("utf-8"))
            except Exception:
                continue
            if isinstance(msg, dict) and isinstance(msg.get("t"), str):
                try:
                    hub.on_message(client, msg)
                except Exception as e:  # 单条消息出错不影响连接
                    log("[ws] 处理消息失败:", e)
    except (ConnectionError, OSError, TimeoutError):
        pass
    finally:
        try:
            client.send_raw(0x8, b"")
        except Exception:
            pass
        hub.drop(client)


def heartbeat(hub: Hub) -> None:
    while True:
        time.sleep(20)
        for c in list(hub.clients):
            if not c.alive:
                c.closed = True
                try:
                    c.sock.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                continue
            c.alive = False
            c.send_raw(0x9, b"")


# =========================================================
# 4. HTTP 服务
# =========================================================
MIME = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8", ".webmanifest": "application/manifest+json; charset=utf-8",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".gif": "image/gif", ".svg": "image/svg+xml", ".ico": "image/x-icon",
    ".glb": "model/gltf-binary", ".gltf": "model/gltf+json",
    ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf",
    ".mp3": "audio/mpeg", ".mp4": "video/mp4", ".txt": "text/plain; charset=utf-8",
    ".map": "application/json; charset=utf-8",
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "WeisafetyClinic/2.0"
    hub: Hub = None            # set in main()
    patient_dir: Path | None = None
    doctor_dir: Path | None = None
    doctor_at_root = False

    def log_message(self, fmt, *args):  # 静音访问日志
        return

    # ---------- 工具 ----------
    def _json(self, code: int, obj) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    # ---------- 路由 ----------
    def do_OPTIONS(self):
        self.send_response(204)
        self._cors_headers()
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def do_HEAD(self):
        self.do_GET(head_only=True)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path or "/")
        if path == "/api/reset":
            hub = self.hub
            with hub.lock:
                removed = 0
                for room in list(hub.orders):
                    if hub.orders[room].get("status") != "done":
                        hub.orders.pop(room, None)
                        db.delete_order(room)
                        removed += 1
                hub.broadcast_queue()
            return self._json(200, {"ok": True, "removed": removed})
        if path == "/api/import-cases":
            rows = importer.load_cases_jsonl(settings.CASES_JSONL)
            if not rows:
                return self._json(400, {"ok": False, "error": "cases.jsonl 里没有可用病例"})
            n = db.replace_cases("test", rows)
            return self._json(200, {"ok": True, "cases": n, "source": str(settings.CASES_JSONL)})
        if path == "/api/import-docx":
            try:
                info = importer.import_document(settings.DOCX_PATH)
                return self._json(200, {"ok": True, **info})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        if path == "/api/triage/check":
            analyze = _triage_engine()
            if not analyze:
                return self._json(501, {"error": "triage engine not available"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}")
            except Exception:
                body = {}
            cases = [{"case_id": o.get("case_id"), "text": o.get("text"), "expected_route": o.get("route")}
                     for o in [dict(r) for r in db.list_cases("test") + db.list_cases("public")]]
            res = analyze(str(body.get("text") or "")[:4000], body.get("signals") or {}, cases)
            current = str(body.get("urgency") or "green")
            rank = {"green": 0, "amber": 1, "red": 2}
            suggested = res["suggested"]
            if rank.get(suggested, 0) < rank.get(current, 0):
                suggested = current
            return self._json(200, {
                "current": current, "suggested": suggested,
                "escalated": rank.get(suggested, 0) > rank.get(current, 0),
                "score": res["score"], "confidence": res["confidence"],
                "reasons": res["reasons"], "matched": res["matched"][:3],
                "signals": res["signals"], "caseCount": len(cases),
            })
        self.send_error(404)

    def do_GET(self, head_only: bool = False):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path or "/")

        if path == "/ws":
            if (self.headers.get("Upgrade") or "").lower() != "websocket":
                self.send_error(400, "websocket only")
                return
            self._ws_handshake()
            return

        if path.startswith("/api/"):
            return self._api(path)

        return self._static(path, head_only)

    # ---------- API ----------
    def _api(self, path: str):
        hub = self.hub
        if path == "/api/health":
            return self._json(200, {
                "ok": True, "time": now_ms(), "orders": len(hub.orders), "stats": hub.stats(),
                "doctors": len(hub.doctors()), "rooms": len(hub.rooms),
                "ips": lan_ips(), "httpPort": settings.PORT,
                "httpsPort": settings.HTTPS_PORT if HTTPS_ACTIVE else 0,
                "publicIp": hub.public_ip, "turn": ice_conf()["hasTurn"],
                "backend": "python", "db": str(settings.DB_PATH),
            })
        if path == "/api/ice":
            return self._json(200, ice_conf())
        if path == "/api/doctors":
            return self._json(200, {"doctors": DOCTORS})
        if path == "/api/slots":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                day = int(q.get("day", ["0"])[0])
            except ValueError:
                day = 0
            day = max(0, min(2, day))
            return self._json(200, {"day": day, "slots": day_slots(day)})
        if path == "/api/orders":
            with hub.lock:
                return self._json(200, {"orders": [hub.public_order(o) for o in hub.orders.values()],
                                        "stats": hub.stats()})
        if path == "/api/cases":
            kind = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("kind", [None])[0]
            rows = db.list_cases(kind)
            return self._json(200, {"total": len(rows), "cases": rows, "stats": db.case_stats()})
        if path.startswith("/api/cases/"):
            case_id = path[len("/api/cases/"):]
            rows = [c for c in db.list_cases() if c["case_id"] == case_id]
            return self._json(200, rows[0] if rows else {})
        if path == "/api/case-stats":
            return self._json(200, db.case_stats())
        if path == "/api/documents":
            with_text = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("text", ["0"])[0] == "1"
            return self._json(200, {"documents": db.list_documents(with_text=with_text)})
        self.send_error(404)

    # ---------- 静态 ----------
    def _static(self, path: str, head_only: bool):
        root, rel = self._resolve(path)
        if root is None:
            self.send_error(404)
            return
        target = (root / rel.lstrip("/")).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            self.send_error(403)
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            self.send_error(404)
            return
        size = target.stat().st_size
        ctype = MIME.get(target.suffix.lower()) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        partial = False
        if rng and rng.startswith("bytes="):
            try:
                a, _, b = rng[6:].partition("-")
                start = int(a) if a else 0
                end = int(b) if b else size - 1
                end = min(end, size - 1)
                partial = start <= end < size
            except Exception:
                partial = False
        length = end - start + 1 if partial else size
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store, must-revalidate")
        self._cors_headers()
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if head_only:
            return
        with open(target, "rb") as f:
            if partial:
                f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(65536, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except Exception:
                    break
                remaining -= len(chunk)

    def _resolve(self, path: str) -> tuple[Path | None, str]:
        if self.doctor_at_root and self.doctor_dir:
            if path.startswith("/backend") or path.startswith("/.git"):
                return None, ""
            # 部署形态下医生端就在根路径，同时兼容 /doctor/ 访问
            if path == "/doctor":
                return self.doctor_dir, "/index.html"
            if path.startswith("/doctor/"):
                return self.doctor_dir, path[len("/doctor"):]
            return self.doctor_dir, path
        if path == "/doctor" or path.startswith("/doctor/"):
            if not self.doctor_dir:
                return None, ""
            return self.doctor_dir, path[len("/doctor"):]
        if not self.patient_dir:
            return None, ""
        return self.patient_dir, path

    # ---------- WS 握手 ----------
    def _ws_handshake(self):
        key = self.headers.get("Sec-WebSocket-Key") or ""
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.close_connection = True
        ws_session(self.hub, self.connection, self.rfile, self.wfile)


# =========================================================
# 5. 工具：网卡 / ICE / 公网 IP
# =========================================================
def lan_ips() -> list[str]:
    out = []
    try:
        for name, addrs in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = addrs[0]
            if ip and not ip.startswith("127.") and ip not in out:
                out.append(ip)
    except Exception:
        pass
    if not out:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            out.append(s.getsockname()[0])
            s.close()
        except Exception:
            pass
    return out


def ice_conf() -> dict:
    raw = {"stun": ["stun:stun.miwifi.com:3478", "stun:stun.qq.com:3478", "stun:stun.chat.bilibili.com:3478", "stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"], "turn": []}
    try:
        if settings.ICE_FILE.exists():
            raw = json.loads(settings.ICE_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        log("[ice] ice.json 解析失败，用默认值:", e)
    servers = []
    stun = [s for s in (raw.get("stun") or []) if s]
    if stun:
        servers.append({"urls": stun})
    for t in raw.get("turn") or []:
        if isinstance(t, dict) and t.get("urls"):
            servers.append({"urls": t["urls"], "username": t.get("username", ""),
                            "credential": t.get("credential", "")})
    env_turn = os.environ.get("TURN_URL")
    if env_turn:
        servers.append({"urls": env_turn, "username": os.environ.get("TURN_USER", ""),
                        "credential": os.environ.get("TURN_PASS", "")})
    has_turn = any(str(s.get("urls", "")).startswith(("turn:", "turns:")) for s in servers)
    return {"iceServers": servers, "hasTurn": has_turn}


def stun_public_ip() -> str:
    """发一个 STUN Binding 请求，拿本机在公网侧看到的地址。"""
    tid = secrets.token_bytes(12)
    req = struct.pack(">HHI", 0x0001, 0, 0x2112A442) + tid
    for host, port in (("stun.l.google.com", 19302), ("stun1.l.google.com", 19302),
                       ("stun.cloudflare.com", 3478)):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(2.2)
            sock.sendto(req, (host, port))
            data, _ = sock.recvfrom(2048)
            sock.close()
            if len(data) < 20 or data[0:2] != b"\x01\x01":
                continue
            off = 20
            while off + 4 <= len(data):
                typ, ln = struct.unpack(">HH", data[off:off + 4])
                val = off + 4
                if typ in (0x0020, 0x0001) and ln >= 8 and data[val + 1] == 0x01:
                    if typ == 0x0020:
                        x = struct.unpack(">I", data[val + 4:val + 8])[0] ^ 0x2112A442
                        return ".".join(str((x >> s) & 0xFF) for s in (24, 16, 8, 0))
                    return ".".join(str(b) for b in data[val + 4:val + 8])
                off = val + ln + ((4 - ln % 4) % 4)
        except Exception:
            continue
    return ""


# =========================================================
# 6. 启动
# =========================================================
def main() -> None:
    global HTTPS_ACTIVE
    settings.ensure_dirs()
    hub = Hub()
    patient, doctor, doctor_at_root = resolve_sites()

    Handler.hub = hub
    Handler.patient_dir = patient
    Handler.doctor_dir = doctor
    Handler.doctor_at_root = doctor_at_root

    srv = ThreadingHTTPServer((settings.HOST, settings.PORT), Handler)
    srv.daemon_threads = True
    threading.Thread(target=heartbeat, args=(hub,), daemon=True).start()

    log("")
    log("  胃安 · 在线问诊服务已启动（Python 后端）")
    log("  ------------------------------------------------")
    if patient:
        log(f"  患者端   http://127.0.0.1:{settings.PORT}/")
    if doctor:
        where = "/" if doctor_at_root else "/doctor/"
        log(f"  医生端   http://127.0.0.1:{settings.PORT}{where}")
    for ip in lan_ips():
        log(f"  局域网   http://{ip}:{settings.PORT}/")
    log(f"  API      /api/health  /api/ice  /api/cases  /api/case-stats  /api/documents")
    log(f"  数据库   {settings.DB_PATH}")
    log("  按 Ctrl+C 停止")
    log("")

    def public_ip_worker():
        ip = stun_public_ip()
        if ip:
            hub.public_ip = ip
            log(f"  公网映射 {ip}（跨网络见 README_跨网络.md）")

    threading.Thread(target=public_ip_worker, daemon=True).start()

    # ---- 可选：8443 HTTPS（手机同 Wi-Fi 开摄像头必须）----
    if settings.CERT_PEM.exists() and settings.KEY_PEM.exists():
        try:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(str(settings.CERT_PEM), str(settings.KEY_PEM))
            tls_srv = ThreadingHTTPServer((settings.HOST, settings.HTTPS_PORT), Handler)
            tls_srv.daemon_threads = True
            tls_srv.socket = ctx.wrap_socket(tls_srv.socket, server_side=True)
            threading.Thread(target=tls_srv.serve_forever, daemon=True).start()
            HTTPS_ACTIVE = True
            log(f"  安全地址 https://127.0.0.1:{settings.HTTPS_PORT}/   （手机用这个）")
            for ip in lan_ips():
                log(f"           https://{ip}:{settings.HTTPS_PORT}/")
            log("  第一次打开会提示证书不受信任，点“高级 → 继续访问”即可。")
        except Exception as e:
            log(f"[https] 启动失败，只开 HTTP：{e}")
    else:
        log("[https] 没有 server/cert/cert.pem + key.pem，只开 HTTP（公网部署由外层 Caddy/隧道提供 https）")
    log("")

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log("\n  已停止")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()

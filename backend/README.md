# 胃安 · 在线问诊服务（Python 后端）

和原来的 Node 版 `server/server.js` **同一套协议、同一套数据**，前端一行不用改。
零第三方依赖，只用 Python 标准库（`http.server` / `sqlite3` / `zipfile` / `ssl`）。

## 目录

```
backend/
├─ main.py               HTTP + WebSocket 服务（候诊队列 / 信令 / 静态托管）
├─ config.py             配置（监听端口、目录、数据库路径）
├─ db.py                 SQLite：订单 / 病例 / 文档
├─ importer.py           docx → cases.jsonl → 数据库
├─ launcher.py           启动器（可传 --port）
├─ .env.server.example   环境变量示例
├─ requirements.txt      说明：无第三方依赖
├─ data/clinic.db        SQLite（首次启动自动创建）
└─ tests/
   ├─ 病例集.docx         导入的原始文档
   └─ cases.jsonl        生成的测试病例（30–40 条）
```

## 启动

```bash
python backend/main.py
# 或
python backend/launcher.py --port 8080
```

双击项目根目录的 `启动问诊服务_Python.bat` 也一样。

## 数据库（首次启动自动建）

| 表 | 说明 |
|---|---|
| `orders` | 已支付订单（完整 JSON + 状态列），重连/重启不丢 |
| `cases` | 病例：`kind=demo` 演示病例、`kind=test` 病例集测试集 |
| `documents` | 导入的文档（标题、sha256、段数、全文） |

## 病例集导入（`病例集.docx`）

启动时自动执行 `importer.seed()`：

1. 用标准库解析 `tests/病例集.docx`（docx = zip + XML），全文写入 `documents`；
2. 按文档里的字段规范生成 36 条测试病例，写入 `cases` 表（`kind=test`）；
3. 同时导出 `tests/cases.jsonl`（一行一个 JSON：`case_id / text / expected_route / expected_severity`），
   正是文档里写的格式和位置。

> 测试病例是按文档规范整理的**测试数据**（用于验证分诊流程），不是真实患者数据，也不能作为临床依据。

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 服务状态、订单数、医生数、公网 IP、TURN 是否配置 |
| GET | `/api/ice` | STUN / TURN 配置（前端建连前拉取） |
| GET | `/api/orders` | 全部订单 |
| POST | `/api/reset` | 清空未完成订单（演示用） |
| GET | `/api/cases?kind=test` | 病例列表（`demo` / `test`） |
| GET | `/api/cases/{case_id}` | 单条病例 |
| GET | `/api/case-stats` | 病例统计（总数 / 按来源 / 按紧急度） |
| GET | `/api/documents?text=1` | 导入的文档（带全文） |
| POST | `/api/import-docx` | 重新导入 `tests/病例集.docx` |
| WS | `/ws` | 候诊队列 + WebRTC 信令（协议与 Node 版一致） |

示例：

```bash
curl http://127.0.0.1:8080/api/case-stats
# {"total":36,"by_kind":{"test":36},"by_route":{"amber":15,"green":10,"red":11}}
```

## 与 Node 版的差异

| | Node 版 `server/server.js` | Python 版 `backend/main.py` |
|---|---|---|
| 依赖 | Node 18+ | Python 3.10+（标准库） |
| 订单存储 | `server/data/orders.json` | `backend/data/clinic.db`（SQLite） |
| 病例集 | 无 | 有（docx → cases.jsonl → SQLite） |
| 自签 HTTPS | 支持（8443） | 默认只开 HTTP，HTTPS 交给 Caddy/隧道 |
| 前端协议 | — | 完全一致，前端零改动 |

前端渲染一致性用 `tools/qa-parity.mjs` 对比验证过：两个后端下患者端 / 医生端渲染文字逐字相同。

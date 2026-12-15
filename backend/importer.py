"""病例集导入：docx → documents 表 + cases 表 + tests/cases.jsonl

对应《病例集.docx》里写的规范：
  - 文件名：cases.jsonl
  - 放置位置：backend/tests/cases.jsonl
  - 每行一个 JSON：case_id / text / expected_route / expected_severity
  - 规模：30–40 条

docx 本身用标准库解析（docx 就是 zip + xml），不依赖 python-docx。
"""
from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import db
from config import settings

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_paragraphs(path: Path) -> list[str]:
    """从 .docx 里按顺序取出段落文本（标准库实现）。"""
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    root = ET.fromstring(xml)
    out: list[str] = []
    for p in root.iter(W + "p"):
        text = "".join(t.text or "" for t in p.iter(W + "t"))
        text = text.strip()
        if text:
            out.append(text)
    return out


def import_document(path: Path) -> dict:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    paragraphs = docx_paragraphs(path)
    text = "\n".join(paragraphs)
    title = paragraphs[0] if paragraphs else path.stem
    db.save_document(title, str(path), digest, len(paragraphs), len(text), text)
    return {"title": title, "paragraphs": len(paragraphs), "chars": len(text), "sha256": digest}


# ---------------------------------------------------------------------------
# 测试病例（30–40 条）
# 说明：按《病例集.docx》的字段规范整理的症状描述测试集，用于验证分诊流程，
#       不是真实患者数据，也不能当临床依据。
# expected_route: green=可先观察 / amber=尽快就医 / red=立即处理
# ---------------------------------------------------------------------------
SOURCE = "病例集.docx 规范生成（测试用，非临床数据）"

TEST_CASES: list[tuple[str, str, str, str]] = [
    ("T001", "饭后老是打嗝、肚子胀，过一会儿自己就好了，没有疼，也没有瘦。", "green", "低"),
    ("T002", "最近压力大，吃一点就饱，偶尔反酸，晚上躺下更明显，没有黑便。", "green", "低"),
    ("T003", "喝了咖啡就胃里发热，停两天就好，没吐过血，体重没变。", "green", "低"),
    ("T004", "三天没大便，肚子有点胀，放屁多，没有剧烈腹痛。", "green", "低"),
    ("T005", "吃辣以后拉了一次稀，第二天就正常了，没有发烧。", "green", "低"),
    ("T006", "打嗝带酸味，饭后明显，睡觉垫高枕头会好一些。", "green", "低"),
    ("T007", "早上空腹时上腹隐隐不舒服，吃点东西能缓解，持续一周。", "green", "低"),
    ("T008", "最近总感觉肚子咕咕叫，排气多，大便成形，没有血。", "green", "低"),
    ("T009", "偶尔恶心，闻到油烟味明显，没有呕吐，月经正常。", "amber", "中"),
    ("T010", "反复反酸烧心三个月，最近一周夜里会被呛醒。", "amber", "中"),
    ("T011", "上腹胀痛两周，饭后加重，吃胃药能缓解但停药又犯。", "amber", "中"),
    ("T012", "大便一天三四次，偏稀，带黏液，没有血，持续十天。", "amber", "中"),
    ("T013", "体检查出幽门螺杆菌阳性，平时偶尔胃胀，想看看要不要处理。", "amber", "中"),
    ("T014", "长期吃止痛药（关节痛），最近上腹不舒服，没有黑便。", "amber", "中"),
    ("T015", "大便表面带一点鲜血，手纸上有，肛门有点疼。", "amber", "中"),
    ("T016", "最近三个月体重掉了四公斤，没刻意减肥，胃口也差了。", "amber", "中"),
    ("T017", "饭后上腹绞痛，伴恶心，吐过一次，吐完舒服一些。", "amber", "中"),
    ("T018", "夜里上腹痛醒，坐起来会好一点，最近反复出现。", "amber", "中"),
    ("T019", "吞咽时胸口有点堵，尤其是干饭，要喝水才咽得下。", "amber", "中"),
    ("T020", "腹泻和便秘交替一个多月，肚子胀，情绪紧张时更明显。", "amber", "中"),
    ("T021", "呕出一口咖啡色的东西，量不多，人有点发晕。", "red", "高"),
    ("T022", "大便发黑发亮，像柏油一样，这两天头晕乏力。", "red", "高"),
    ("T023", "突然剧烈腹痛，肚子硬得像板子，碰一下就疼。", "red", "高"),
    ("T024", "吐血，鲜红色，大概小半杯，心慌出汗。", "red", "高"),
    ("T025", "腹痛伴发烧 39 度，一阵一阵加重，不敢按肚子。", "red", "高"),
    ("T026", "持续呕吐一整天，喝水也吐，尿很少，站起来眼前发黑。", "red", "高"),
    ("T027", "大便带血混在便里，颜色暗红，最近脸色苍白。", "red", "高"),
    ("T028", "上腹痛放射到后背，伴冷汗、恶心，含服硝酸甘油不缓解。", "red", "高"),
    ("T029", "肚子摸到一个硬块，最近越来越明显，体重也在降。", "red", "高"),
    ("T030", "黑便三天，今天站起来晕倒过一次。", "red", "高"),
    ("T031", "反复口腔溃疡伴腹痛腹泻，关节也疼，持续两个月。", "amber", "中"),
    ("T032", "胃镜报告写慢性萎缩性胃炎伴肠化，想问问多久复查。", "amber", "中"),
    ("T033", "喝酒后上腹剧痛，弯腰抱膝会好一点，已经疼了两个小时。", "red", "高"),
    ("T034", "孕妇，上腹烧灼感明显，吃药怕影响胎儿，想问问怎么办。", "amber", "中"),
    ("T035", "最近总嗳气、口苦，早上起来嘴里发酸，没有腹痛。", "green", "低"),
    ("T036", "换季时胃不舒服，喝粥就好，平时能吃能睡。", "green", "低"),
]


def build_test_cases() -> list[dict]:
    rows = []
    for case_id, text, route, severity in TEST_CASES:
        rows.append({
            "case_id": case_id,
            "title": text[:18],
            "text": text,
            "expected_route": route,
            "expected_severity": severity,
            "source": SOURCE,
        })
    return rows


def load_cases_jsonl(path: Path) -> list[dict]:
    """读用户自己维护的 cases.jsonl（字段同文档：case_id/text/expected_route/expected_severity）。"""
    rows = []
    if not path.exists():
        return rows
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            if not d.get("case_id") or not d.get("text"):
                continue
            rows.append({
                "case_id": str(d["case_id"]),
                "title": str(d.get("title") or d["text"])[:18],
                "text": str(d["text"]),
                "expected_route": str(d.get("expected_route") or ""),
                "expected_severity": str(d.get("expected_severity") or ""),
                "source": str(d.get("source") or "cases.jsonl"),
            })
    return rows


def seed_public(jsonl: Path) -> int:
    """启动时把 backend/data/cases_public.jsonl 导进 cases(kind='public')，只导一次。"""
    if not jsonl.exists() or db.list_cases("public"):
        return 0
    rows = []
    for line in jsonl.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        if not d.get("case_id") or not d.get("text"):
            continue
        rows.append({
            "case_id": str(d["case_id"]), "title": str(d.get("disease") or d["text"])[:18],
            "text": str(d["text"]), "expected_route": str(d.get("expected_route") or ""),
            "expected_severity": str(d.get("expected_severity") or ""),
            "source": str(d.get("source") or "public"),
        })
    if not rows:
        return 0
    db.replace_cases("public", rows)
    return len(rows)


def write_jsonl(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps({
                "case_id": r["case_id"],
                "text": r["text"],
                "expected_route": r["expected_route"],
                "expected_severity": r["expected_severity"],
            }, ensure_ascii=False) + "\n")


def seed() -> dict:
    """首次启动时把 docx 和病例集灌进数据库；已有就不重复灌。"""
    db.init_db()
    result = {"document": None, "cases": 0, "jsonl": str(settings.CASES_JSONL)}

    docs = db.list_documents()
    if not docs and settings.DOCX_PATH.exists():
        result["document"] = import_document(settings.DOCX_PATH)

    existing = db.list_cases("test")
    if not existing:
        rows = build_test_cases()
        result["cases"] = db.replace_cases("test", rows)
        write_jsonl(rows, settings.CASES_JSONL)
    else:
        result["cases"] = len(existing)
        if not settings.CASES_JSONL.exists():
            write_jsonl(existing, settings.CASES_JSONL)

    # 公开数据集（backend/data/cases_public.jsonl），有就导一次
    try:
        result["publicCases"] = seed_public(settings.DATA_DIR / "cases_public.jsonl")
    except Exception:
        result["publicCases"] = 0

    return result

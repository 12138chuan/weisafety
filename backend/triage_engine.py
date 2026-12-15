"""胃安 · 分诊加权引擎（患者端后端用）

用多种信号交叉验证，提高分诊准确度。所有信号都只会「往上调」：

  1. 症状文本里的危险信号（带否定判断，「没有黑便」不会误触发）
  2. 结构化问卷信号（年龄、疼痛评分、夜间痛醒、大便性状、持续时间）
  3. 病例库相似度（《病例集.docx》导入的 cases 表，leave-one-out 评估）
  4. 组合投票：red 优先，amber 累计到阈值才升级，减少过度分诊

对外只暴露 analyze(text, signals, cases)，返回：
  {suggested, score, confidence, reasons, matched, signals}

单独运行可做留一法评估：
    python patient_backend/eval_cases.py
"""
from __future__ import annotations

import math
import re
import sqlite3
from pathlib import Path

ROUTE_RANK = {"green": 0, "amber": 1, "red": 2}

# ---------------- 文本危险信号 ----------------
# (词, 分值, 归类)  3 分=红旗（直接 red）；1 分=黄旗（累计）
TERM_RULES: list[tuple[str, int, str]] = [
    ("呕血", 3, "呕血"), ("吐血", 3, "呕血"), ("呕咖啡", 3, "呕血"), ("咖啡色", 3, "呕血"), ("咖啡样", 3, "呕血"),
    ("黑便", 3, "黑便"), ("大便黑", 3, "黑便"), ("发黑", 3, "黑便"), ("柏油", 3, "黑便"),
    ("便血", 2, "便血"), ("鲜血", 2, "便血"), ("暗红", 2, "便血"), ("血便", 2, "便血"), ("带血", 2, "便血"), ("混在便里", 3, "便血"),
    ("剧烈腹痛", 3, "剧烈腹痛"), ("剧痛", 3, "剧烈腹痛"), ("肚子硬", 3, "剧烈腹痛"), ("板状", 3, "剧烈腹痛"), ("刀割", 3, "剧烈腹痛"), ("不敢按", 3, "腹膜刺激"),
    ("晕厥", 3, "晕厥"), ("晕倒", 3, "晕厥"), ("眼前发黑", 2, "头晕"), ("冷汗", 2, "冷汗"),
    ("体重下降", 2, "体重下降"), ("消瘦", 2, "体重下降"), ("瘦了", 1, "体重下降"), ("掉了四公斤", 2, "体重下降"),
    ("吞咽困难", 2, "吞咽困难"), ("咽不下", 2, "吞咽困难"),
    ("胸痛", 3, "胸痛"), ("放射到后背", 3, "胸痛"), ("硝酸甘油", 3, "胸痛"),
    ("发烧", 1, "发热"), ("高烧", 2, "发热"), ("体温", 1, "发热"),
    ("包块", 3, "包块"), ("硬块", 3, "包块"),
    ("夜醒", 1, "夜间痛"), ("夜间痛醒", 1, "夜间痛"),
    ("贫血", 1, "贫血"), ("脸色苍白", 2, "贫血"), ("面色苍白", 2, "贫血"),
    ("皮肤发黄", 1, "黄疸"), ("眼白发黄", 1, "黄疸"), ("尿色深", 1, "黄疸"), ("黄疸", 1, "黄疸"), ("39 度", 2, "发热"), ("39度", 2, "发热"),
]

NEGATIONS = ("没有", "没", "无", "未见", "否认", "不伴", "未出现", "并无", "不")


def _negated(text: str, idx: int) -> bool:
    """看词前面 6 个字里有没有否定词（「没有黑便」「无呕血」）。"""
    window = text[max(0, idx - 6):idx]
    return any(window.endswith(n) or (n in window and len(window) - window.rindex(n) <= 4) for n in NEGATIONS)


def text_signals(text: str) -> tuple[int, str, list[str]]:
    text = text or ""
    score = 0
    route = "green"
    reasons: list[str] = []
    for term, weight, label in TERM_RULES:
        start = 0
        hit = False
        while True:
            i = text.find(term, start)
            if i < 0:
                break
            if not _negated(text, i):
                hit = True
                break
            start = i + len(term)
        if hit:
            score += weight
            if weight >= 3:
                route = "red"
            elif route != "red":
                route = "amber"
            if label not in reasons:
                reasons.append(label)
    return score, route, reasons


# ---------------- 结构化信号 ----------------
def struct_signals(sig: dict | None) -> tuple[int, str, list[str]]:
    sig = sig or {}
    score = 0
    route = "green"
    reasons: list[str] = []

    def bump(points: int, r: str, label: str) -> None:
        nonlocal score, route
        score += points
        if ROUTE_RANK[r] > ROUTE_RANK[route]:
            route = r
        if label not in reasons:
            reasons.append(label)

    stool = str(sig.get("stool") or "")
    if stool in ("black", "黑便") or sig.get("black_stool"):
        bump(3, "red", "黑便")
    if sig.get("vomit_blood"):
        bump(3, "red", "呕血")
    if sig.get("fever") or sig.get("temperature", 0) >= 38.5:
        bump(1, "amber", "发热")
    if sig.get("weight_loss"):
        bump(2, "amber", "体重下降")
    if sig.get("dysphagia"):
        bump(2, "amber", "吞咽困难")
    if sig.get("night_pain"):
        bump(1, "amber", "夜间痛醒")
    try:
        sev = int(sig.get("severity") or 0)
    except (TypeError, ValueError):
        sev = 0
    if sev >= 9:
        bump(2, "amber", "疼痛评分≥9")
    elif sev >= 7:
        bump(1, "amber", "疼痛评分≥7")
    try:
        age = int(sig.get("age") or 0)
    except (TypeError, ValueError):
        age = 0
    if age >= 55:
        bump(2, "amber", "55 岁以上新发症状")
    elif age >= 45:
        bump(1, "amber", "45 岁以上新发症状")
    if str(sig.get("duration") or "") in ("recurrent", "month"):
        bump(1, "amber", "症状持续较久")
    return score, route, reasons


# ---------------- 病例库相似度 ----------------
def _grams(text: str) -> set[str]:
    s = re.sub(r"[^\u4e00-\u9fa5a-z0-9]", "", (text or "").lower())
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def similarity(text: str, cases: list[dict]) -> tuple[str, list[dict], int]:
    q = _grams(text)
    if not q or not cases:
        return "green", [], 0
    scored = []
    for c in cases:
        s = len(q & _grams(c.get("text") or "")) / math.sqrt(len(q) * max(1, len(_grams(c.get("text") or ""))))
        scored.append({"case_id": c.get("case_id"), "text": c.get("text"), "route": c.get("expected_route"),
                       "score": round(s, 3)})
    scored.sort(key=lambda x: x["score"], reverse=True)
    top = scored[0]
    # top3 投票：两条以上同向，算一个弱信号
    votes = [x["route"] for x in scored[:3] if x["score"] > 0.05]
    vote_route = "green"
    if votes.count("red") >= 2:
        vote_route = "red"
    elif votes.count("amber") >= 2:
        vote_route = "amber"
    if top["score"] >= 0.30:
        return top["route"] or vote_route, scored[:3], 2
    if top["score"] >= 0.12:
        return top["route"] or vote_route, scored[:3], 1
    return vote_route, scored[:3], 1 if vote_route != "green" else 0


# ---------------- 组合 ----------------
def analyze(text: str = "", signals: dict | None = None, cases: list[dict] | None = None) -> dict:
    t_score, t_route, t_reasons = text_signals(text)
    s_score, s_route, s_reasons = struct_signals(signals)
    c_route, matched, c_weight = similarity(text, cases or [])

    score = t_score + s_score + c_weight
    red = t_route == "red" or s_route == "red" or (c_route == "red" and c_weight >= 2)
    amber = t_route == "amber" or s_route == "amber" or c_route == "amber"

    if red:
        suggested = "red"
    elif score >= 4:          # 多个黄旗叠加或高相似度黄旗
        suggested = "amber"
    elif amber and score >= 2:
        suggested = "amber"
    else:
        suggested = "green"
    if not amber and not red:
        suggested = "green"

    reasons = []
    if t_reasons:
        reasons.append("症状：" + "、".join(t_reasons[:4]))
    if s_reasons:
        reasons.append("问卷：" + "、".join(s_reasons[:4]))
    if matched and matched[0]["score"] >= 0.18:
        reasons.append("病例库最相近 " + str(matched[0]["case_id"]) + "（" + str(matched[0]["route"]) + "，相似度 " + str(matched[0]["score"]) + "）")

    # 置信度：信号越多、分越高越自信
    confidence = min(0.95, 0.45 + 0.1 * min(4, score) + (0.1 if matched and matched[0]["score"] >= 0.35 else 0))
    return {
        "suggested": suggested,
        "score": score,
        "confidence": round(confidence, 2),
        "reasons": reasons,
        "matched": matched,
        "signals": {"text": t_route, "struct": s_route, "cases": c_route},
    }

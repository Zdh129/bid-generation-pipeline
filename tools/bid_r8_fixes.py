"""项目中间判定层，保留本次来源结论并提供资格承诺配置映射。"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import bid_r7_fixes as R7

ROOT = Path(__file__).resolve().parents[1]
TENDER_ATT3 = ROOT / "work" / "tender_text" / "annex3-example-params.txt"
C_EXCLUDE = {}  # 禁止跨项目按固定Pxx编号回退或改判
STRICT_FR = re.compile(r"要求([<>＜＞])(-?[\d.]+)([^，；]*?)，投标(-?[\d.]+)符合（含等于界限）")
LOG: list[dict] = []
STRICT_LOG: list[dict] = []


def _num_forms(x: str):
    v = float(x)
    return {x, str(int(v))} if v == int(v) else {x, str(v)}


def strict_check(j: dict) -> list[dict]:
    out = []
    tender = re.sub(r"\s", "", TENDER_ATT3.read_text(encoding="utf-8")) if TENDER_ATT3.is_file() else ""
    ev = " ".join(e.get("snippet") or "" for e in j.get("evidence") or [])
    for m in STRICT_FR.finditer(j.get("reason") or ""):
        op, req, unit, off = m.groups()
        in_tender = re.sub(r"\s", "", j["req_text"]) in tender
        tender_strict = bool(re.search(r"[<>＜＞]\s*" + re.escape(req.rstrip("0").rstrip(".") if "." in req else req), j["req_text"])) or \
            any(re.search(r"[<>＜＞]\s*" + re.escape(n) + r"(?![\d.])", j["req_text"]) for n in _num_forms(req))
        offer_strict = any(re.search(r"[<>＜＞]\s*" + re.escape(n) + r"(?![\d.])", ev) for n in _num_forms(off))
        out.append({"id": j["id"], "op": op, "req": req, "unit": unit.strip(), "offer": off, "req_text": j["req_text"],
                    "tender_original_found": in_tender, "tender_strict": tender_strict, "offer_strict": offer_strict,
                    "satisfied": (not tender_strict) or offer_strict,
                    "evidence_file": (j.get("evidence") or [{}])[0].get("file"), "evidence_page": (j.get("evidence") or [{}])[0].get("page")})
    return out


def apply_overlay(judgements: list[dict]) -> list[dict]:
    # 数值比较由本次判定器负责；此层只记录，不根据历史reason格式再次改判。
    js = R7.apply_overlay(judgements)
    LOG.clear(); STRICT_LOG.clear()
    for j, rec in zip(js, R7.OVERLAY_LOG):
        LOG.append({**rec, "r7_after": rec["after"]})
    return js


def cite_with_note(base_cite):
    def _c(j):
        s = base_cite(j)
        n = (j or {}).get("r7_note")
        if not n:
            return s
        r = (j or {}).get("r7_rule") or ""
        if r == "人工指定" or r.endswith("守卫") or r.endswith("待确认"):
            return f"【待确认】{n}"
        if r.startswith("S"):
            return f"【负偏离】{n} {s}"
        return f"{n} {s}"
    return _c


def install(bid_r4_fixes_mod, bid_r2_helpers_mod):
    if getattr(bid_r4_fixes_mod.load_judgement_index, "_r8", False):
        return

    def load_with_overlay():
        data = json.loads(bid_r4_fixes_mod.JUDGE_JSON.read_text(encoding="utf-8"))
        js = apply_overlay(data["judgements"])
        by_dev = defaultdict(list)
        for j in js:
            by_dev[int(j["device_seq"])].append(j)
        return {(seq, k): j for seq, lst in by_dev.items() for k, j in enumerate(lst, 1)}
    load_with_overlay._r8 = True
    bid_r4_fixes_mod.load_judgement_index = load_with_overlay
    bid_r2_helpers_mod.cite_evidence = cite_with_note(bid_r2_helpers_mod.cite_evidence)


def device_summary() -> dict[int, str]:
    """偏离情况（设备汇总）：负偏离 > 待确认（含无证据待确认）> 正偏离 > 响应；非全部响应时写明各类条数。"""
    by = defaultdict(Counter)
    for x in LOG:
        a = x["after"]
        by[x["device_seq"]]["待确认" if a in ("待确认", "无证据待确认") else a] += 1
    out = {}
    for seq, c in by.items():
        parts = [f"{k}{c[k]}项" for k in ("负偏离", "待确认", "正偏离") if c.get(k)]
        out[seq] = "响应" if not parts else "；".join(parts)
    return out


def summary() -> dict:
    L = LOG
    b, a = Counter(x["before"] for x in L), Counter(x["after"] for x in L)
    r7a = Counter(x["r7_after"] for x in L)
    agree = lambda key: sum(1 for x in L if x[key] == x["v8"])
    return {"n": len(L), "dist_before": dict(b), "dist_r7": dict(r7a), "dist_after": dict(a),
            "by_rule": dict(Counter(x["rule"] for x in L if x["rule"])),
            "v8_agree_before": agree("before"), "v8_agree_r7": agree("r7_after"), "v8_agree_after": agree("after"),
            "changed": [x for x in L if x["rule"]], "still_disagree": [x for x in L if x["after"] != x["v8"]],
            "strict_check": STRICT_LOG}


# ---- 招标文件 3.3「资格承诺函（仅供参考）」原文（work/r7/tender_main_raw.txt 第 1737–1818 行），照录；
#      本标书补入的条目标注「（待公司确认属实）」
ADDED_MARK = "（待公司确认属实）"
STAR_COMMIT = "商务要求及技术★条款响应以本投标文件逐条响应和对应证明材料为准。"


def qualification_letter() -> list[tuple[str, bool]]:
    from project_sections import project_data
    configured = project_data().get("qualification_commitments") or []
    out = []
    for row in configured:
        if isinstance(row, str):
            out.append((row + ADDED_MARK, True))
        elif isinstance(row, dict) and row.get("text"):
            confirmed = row.get("confirmed") is True
            out.append((row["text"] + ("" if confirmed else ADDED_MARK), not confirmed))
        else:
            raise ValueError("qualification_commitments 每条须为文本或含text/confirmed的对象")
    if not out:
        out.append(("投标人资格承诺按招标文件规定格式逐条签署确认。" + ADDED_MARK, True))
    return out

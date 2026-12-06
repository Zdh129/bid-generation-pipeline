"""项目基础判定保留层，不应用历史固定条款或宽松整体声明规则。"""
from __future__ import annotations

import copy
import glob
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TBD = "待确认"
MANUAL_TBD = {}  # 旧项目固定行号的人工改判不适用于新输入
EXCLUSIVE = [("手动", ["全自动", "自动"]), ("自动", ["手动"]), ("活塞", ["涡旋", "螺杆"]), ("涡旋", ["活塞", "螺杆"]),
             ("风冷", ["水冷"]), ("水冷", ["风冷"]), ("单相", ["三相"]), ("三相", ["单相"]), ("无油", ["有油", "含油"]),
             ("立式", ["卧式"]), ("卧式", ["立式"])]
OVERLAY_LOG: list[dict] = []


def _att_text(seq: int, kinds=("confirm", "other", "commitment")) -> dict[str, str]:
    out = {}
    for f in sorted(glob.glob(str(ROOT / "work" / "att_corpus" / f"eq{seq:02d}_*.json"))):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        if d.get("kind") not in kinds:
            continue
        pts = d.get("page_texts") or []
        out[d["file"]] = " ".join(p if isinstance(p, str) else (p.get("text") or "") for p in pts)
    return out


def contradiction(seq: int, req: str) -> str | None:
    """招标条款里的互斥特征词 a + 部件名 head，附件中出现「对立词 b …… head」且附件该部件处不含 a → 返回矛盾说明。"""
    texts = _att_text(seq)
    for a, bs in EXCLUSIVE:
        for m in re.finditer(a, req):
            if a == "自动" and req[max(0, m.start() - 1):m.start()] in ("全", "手"):
                continue
            tail = re.sub(r"^[式型的]", "", req[m.end():])
            head = re.match(r"[\u4e00-\u9fff]{2,3}", tail)
            if not head:
                continue
            h = head.group(0)
            for fn, t in texts.items():
                t2 = re.sub(r"\s+", "", t)
                if re.search(re.escape(a) + r"[\u4e00-\u9fff式]{0,6}?" + re.escape(h[:2]), t2):
                    continue  # 附件同部件也写了 a，不算矛盾
                for b in bs:
                    mb = re.search(re.escape(b) + r"[\u4e00-\u9fff式]{0,6}?" + re.escape(h[:2]), t2)
                    if mb:
                        return f"招标要求「{a}…{h}」，附件《{fn[:28]}》写「{mb.group(0)}」"
    return None


def has_confirm_letter(seq: int) -> str | None:
    t = _att_text(seq, kinds=("confirm",))
    return next(iter(t), None)


def apply_overlay(judgements: list[dict]) -> list[dict]:
    """保留本次识别判定，不再以整体声明或相关文字自动升级为满足。"""
    OVERLAY_LOG.clear()
    out = []
    for original in judgements:
        j = copy.deepcopy(original)
        before = j.get("verdict") or "待确认"
        j["verdict"] = before
        OVERLAY_LOG.append({"id": j["id"], "device_seq": int(j["device_seq"]),
                            "star": bool(j.get("star")), "req_text": j.get("req_text", ""),
                            "before": before, "after": before, "rule": None, "note": None,
                            "orig_reason": j.get("reason", ""), "v8": j.get("v8_deviation")})
        out.append(j)
    return out


def cite_with_note(base_cite):
    def _c(j):
        s = base_cite(j)
        n = (j or {}).get("r7_note")
        if not n:
            return s
        r = (j or {}).get("r7_rule") or ""
        if r == "人工指定" or r.endswith("守卫"):
            return f"【待确认】{n}"
        return f"{n} {s}"
    return _c


def install(bid_r4_fixes_mod, bid_r2_helpers_mod):
    """把 overlay 装到 r4 对位加载器与证据引用函数上：生成前和生成后断言用同一份 overlay 结论。"""
    orig_load = bid_r4_fixes_mod.load_judgement_index
    if getattr(orig_load, "_r7", False):
        return

    def load_with_overlay():
        data = json.loads(bid_r4_fixes_mod.JUDGE_JSON.read_text(encoding="utf-8"))
        js = apply_overlay(data["judgements"])
        from collections import defaultdict
        by_dev = defaultdict(list)
        for j in js:
            by_dev[int(j["device_seq"])].append(j)
        idx = {}
        for seq, lst in by_dev.items():
            for k, j in enumerate(lst, 1):
                idx[(seq, k)] = j
        return idx
    load_with_overlay._r7 = True
    bid_r4_fixes_mod.load_judgement_index = load_with_overlay
    bid_r2_helpers_mod.cite_evidence = cite_with_note(bid_r2_helpers_mod.cite_evidence)


def overlay_summary() -> dict:
    L = OVERLAY_LOG
    b, a = Counter(x["before"] for x in L), Counter(x["after"] for x in L)
    agree_b = sum(1 for x in L if x["before"] == x["v8"]); agree_a = sum(1 for x in L if x["after"] == x["v8"])
    return {"n": len(L), "dist_before": dict(b), "dist_after": dict(a), "by_rule": dict(Counter(x["rule"] for x in L if x["rule"])),
            "v8_agree_before": agree_b, "v8_agree_after": agree_a,
            "rate_before": (round(agree_b / len(L), 4) if L else None), "rate_after": (round(agree_a / len(L), 4) if L else None),
            "changed": [x for x in L if x["rule"]],
            "still_disagree": [x for x in L if x["after"] != x["v8"]],
            "rule_flips_v8_negative": [x for x in L if x["rule"] in ("B", "B→守卫", "A", "A→守卫") and x["v8"] == "负偏离"]}

"""r10项目复核层：不按固定设备编号排除参数，不虚构缺失或证据。"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
import bid_r9b_fixes as R9B

NP = "未提供"
NP_COMMIT = "（待公司确认属实）"
NOT_PROVIDED = {"credit_screens": {"items": ["国家企业信用信息公示系统", "信用中国", "中国执行信息公开网"]},
                "brand": {"devices": []}, "model": {"devices": []}, "confirm_letter": {"devices": []}}
EXCL_DEVICES = set()
CONFLICT_BRAND = []
LOG10: list[dict] = []
COMMIT_LOG: list[dict] = []
FILLED, cite, device_summary, COMMIT, EV, VOCAB = R9B.FILLED, R9B.cite, R9B.device_summary, R9B.COMMIT, R9B.EV, R9B.VOCAB


def apply_overlay(judgements):
    js = R9B.apply_overlay(judgements)
    LOG10.clear()
    for j in js:
        j["r10_excluded"] = False
        LOG10.append({"id": j["id"], "device_seq": int(j["device_seq"]), "verdict": j["verdict"],
                      "v8": j.get("v8_deviation"), "excluded": False, "reason": None})
    return js


def cite_with_note(base_cite):
    return R9B.cite_with_note(base_cite)


def install(bid_r4_fixes_mod, bid_r2_helpers_mod):
    if getattr(bid_r4_fixes_mod.load_judgement_index, "_r10_project", False):
        return
    def load_with_overlay():
        data = json.loads(bid_r4_fixes_mod.JUDGE_JSON.read_text(encoding="utf-8"))
        by_dev = defaultdict(list)
        for j in apply_overlay(data["judgements"]):
            by_dev[int(j["device_seq"])].append(j)
        return {(seq, k): j for seq, rows in by_dev.items() for k, j in enumerate(rows, 1)}
    load_with_overlay._r10_project = True
    bid_r4_fixes_mod.load_judgement_index = load_with_overlay
    bid_r2_helpers_mod.cite_evidence = cite_with_note(bid_r2_helpers_mod.cite_evidence)


def consistency():
    reference = [r for r in LOG10 if r["v8"] is not None]
    agree = sum(r["verdict"] == ("无偏离" if r["v8"] == "响应" else r["v8"]) for r in reference)
    common = {"n": len(LOG10), "reference_n": len(reference), "agree_v8": agree if reference else None,
              "rate": round(agree / len(reference), 4) if reference else None,
              "dist": dict(Counter(r["verdict"] for r in LOG10))}
    return {"before": dict(common), "after": {**common, "未提供，不计入": 0}, "excluded": [],
            "still_disagree_after": [r for r in reference if r["verdict"] != ("无偏离" if r["v8"] == "响应" else r["v8"])],
            "note": "未按固定设备编号剔除；无独立参照时一致率为null，所有条款均保留待核验状态或本次材料判定。"}


def summary():
    return {**R9B.summary(), "r10_consistency": consistency(), "r10_not_provided": NOT_PROVIDED}


def qualification_letter_r10():
    rows = R9B.qualification_letter_r9()
    COMMIT_LOG[:] = R9B.COMMIT_LOG
    return rows


def star_commit_text():
    return R9B.star_commit_text()

"""无项目全局状态的复核与表达政策引擎；不重新判定技术参数。

配置、复核记录和来源解析器均由调用者传入。仅当核验人工复核来源时，
通过 source_resolver 返回的原文件读取 SHA256；不读取配置或工作目录。
"""
from __future__ import annotations

import copy
import hashlib
from collections import Counter
from collections.abc import Callable
from pathlib import Path

SourceResolver = Callable[[str], Path | None]


def _normal(text) -> str:
    return " ".join(str(text or "").split())


def _evidence_signature(e: dict) -> tuple[str, str, str]:
    return (str(e.get("file") or ""), str(e.get("page") or ""), _normal(e.get("snippet")))


def review_matches(judgement: dict, review: dict, *, source_resolver: SourceResolver) -> tuple[bool, str]:
    """按原复核层的规则匹配，不以批准标志替代原文及证据核验。"""
    if int(review.get("device_seq", -1)) != int(judgement["device_seq"]):
        return False, "设备序号不一致"
    if _normal(review.get("req_text")) != _normal(judgement.get("req_text")):
        return False, "招标条款原文不一致"
    if review.get("id") is not None and review["id"] != judgement.get("id"):
        return False, "条款标识不一致"
    if review.get("status") != "approved" or not all(_normal(review.get(k)) for k in ("reviewed_by", "reviewed_at", "reason")):
        return False, "缺少明确批准状态或复核人、时间、理由"
    if review.get("verdict") not in ("响应", "无偏离", "正偏离", "负偏离", "待确认"):
        return False, "复核结论不合法"
    evidence = review.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return False, "复核记录没有可核验的证据来源"
    current = {_evidence_signature(e): e for e in judgement.get("evidence") or []}
    for e in evidence:
        if not isinstance(e, dict):
            return False, "证据格式不合法"
        file, page, snippet = _evidence_signature(e)
        if not file or not page.isdigit() or int(page) < 1 or not snippet:
            return False, "证据必须包含文件、正页码和原文片段"
        if (file, page, snippet) not in current:
            return False, "证据文件、页码或原文片段与本次识别输入不一致"
        source = current[(file, page, snippet)]
        if e.get("source_path") and str(e["source_path"]) != str(source.get("source_path") or file):
            return False, "证据原文件路径与本次输入不一致"
        resolved = source_resolver(str(source.get("source_path") or file))
        path = Path(resolved) if resolved is not None else None
        if path is None or not path.is_file():
            return False, "证据原文件不存在或文件名不唯一"
        expected_sha = source.get("source_sha256")
        reviewed_sha = e.get("source_sha256")
        if expected_sha and reviewed_sha != expected_sha:
            return False, "复核记录未匹配本次识别证据的source_sha256"
        if expected_sha or reviewed_sha:
            with path.open("rb") as stream:
                actual_sha = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual_sha != str(expected_sha or reviewed_sha).lower():
                return False, "证据原文件内容SHA256已变化"
    return True, "条款及全部证据来源精确匹配"


def _summary(rows: list[dict], exclusions: list[dict], review_log: list[dict], policy: dict,
             policy_log: list[dict], judgements: list[dict]) -> dict:
    """保留旧最终层的统计键和值，以便入口兼容现有验收报告。"""
    reference = [row for row in rows if row.get("v8") is not None]

    def agree(key):
        return (sum(row.get(key + "_vocab", row.get(key)) == row["v8"] for row in reference)
                if reference else None)

    reference10 = [row for row in exclusions if row["v8"] is not None]
    agree10 = sum(row["verdict"] == ("无偏离" if row["v8"] == "响应" else row["v8"]) for row in reference10)
    common = {"n": len(exclusions), "reference_n": len(reference10),
              "agree_v8": agree10 if reference10 else None,
              "rate": round(agree10 / len(reference10), 4) if reference10 else None,
              "dist": dict(Counter(row["verdict"] for row in exclusions))}
    consistency = {
        "before": dict(common), "after": {**common, "未提供，不计入": 0}, "excluded": [],
        "still_disagree_after": [row for row in reference10 if row["verdict"] !=
                                 ("无偏离" if row["v8"] == "响应" else row["v8"])],
        "note": "未按固定设备编号剔除；无独立参照时一致率为null，所有条款均保留待核验状态或本次材料判定。",
    }
    return {
        "n": len(rows), "vocab_changed_to_无偏离": True,
        "pending_after": [j["id"] for j in judgements if j.get("verdict") in ("待确认", "无证据待确认")],
        "dist_before": dict(Counter(row["before"] for row in rows)),
        "dist_r7": dict(Counter(row["r7_after"] for row in rows)),
        "dist_r8": dict(Counter(row["r8_after"] for row in rows)),
        "dist_after": dict(Counter(row["after"] for row in rows)),
        "by_rule": dict(Counter(row["rule"] for row in rows if row["rule"])),
        "v8_reference_n": len(reference), "v8_agree_before": agree("before"),
        "v8_agree_r7": agree("r7_after"), "v8_agree_r8": agree("r8_after"),
        "v8_agree_after": agree("after"),
        "changed": [row for row in rows if row["rule"]], "strict_check": [],
        "reviewed_decisions": review_log, "deviation_policy": policy,
        "deviation_policy_log": policy_log,
        "still_disagree": [row for row in reference if row["after"] != row["v8"]],
        "r10_consistency": consistency,
        "r10_not_provided": {
            "credit_screens": {"items": ["国家企业信用信息公示系统", "信用中国", "中国执行信息公开网"]},
            "brand": {"devices": []}, "model": {"devices": []}, "confirm_letter": {"devices": []},
        },
    }


def evaluate(judgements: list[dict], *, project: dict, reviews: list[dict],
             source_resolver: SourceResolver) -> dict:
    """显式运行复核、词汇统一及本项目表达政策，返回新对象。

    本函数不运行 OCR、数值判定或配置发现。相同输入与相同原文件字节
    得到相同结果；调用之间不保留可变状态。原判定中的投标值、证据、
    标识和未知扩展字段原样保留，仅执行原最终复核层已有的字段变更。
    """
    if not isinstance(reviews, list) or any(not isinstance(row, dict) for row in reviews):
        raise ValueError("reviewed_decisions 必须是decisions对象列表")
    js = copy.deepcopy(judgements)
    review_rows = copy.deepcopy(reviews)
    policy = copy.deepcopy(project.get("deviation_policy") or {})
    trace, rows, exclusions, review_log, policy_log = [], [], [], [], []
    used: set[int] = set()
    for j in js:
        before = j.get("verdict") or "待确认"
        j["verdict"] = before
        base = {"id": j["id"], "device_seq": int(j["device_seq"]), "star": bool(j.get("star")),
                "req_text": j.get("req_text", ""), "before": before, "after": before,
                "rule": None, "note": None, "orig_reason": j.get("reason", ""), "v8": j.get("v8_deviation")}
        intermediate = {**base, "r7_after": before}
        rec = {**intermediate, "r8_after": before}
        checks, policy_events = [], []
        candidates = [(i, review) for i, review in enumerate(review_rows)
                      if int(review.get("device_seq", -1)) == int(j["device_seq"])
                      and (review.get("id") == j.get("id") or
                           _normal(review.get("req_text")) == _normal(j.get("req_text")))]
        valid = []
        for i, review in candidates:
            used.add(i)
            matched, why = review_matches(j, review, source_resolver=source_resolver)
            check = {"id": j["id"], "decision_index": i, "matched": matched, "reason": why}
            checks.append(check)
            review_log.append(check)
            if matched:
                valid.append((i, review))
        applied_index = None
        if candidates:
            if len(candidates) == 1 and len(valid) == 1:
                applied_index, review = valid[0]
                j["verdict"] = review["verdict"]
                j["r7_rule"], j["r7_note"] = "项目人工复核", review["reason"]
                j["reviewed_decision"] = copy.deepcopy(review)
            else:
                j["verdict"] = "待确认"
                j["r7_rule"], j["r7_note"] = "复核匹配失败", "人工复核来源未匹配或记录有歧义，需重新确认"
            rec.update(after=j["verdict"], rule=j["r7_rule"], note=j["r7_note"])
        if j.get("verdict") == "响应":
            j["verdict"] = "无偏离"
        if policy.get("positive_as_no_deviation") is True and j.get("verdict") == "正偏离":
            if j.get("reviewed_decision") or j.get("source_conflict") or j.get("needs_project_confirmation"):
                effect = {"id": j["id"], "applied": False, "reason": "逐条复核优先或证据仍有冲突待确认"}
            else:
                effect = {"id": j["id"], "applied": True, "before": "正偏离", "after": "无偏离",
                          "rule": "项目偏离表达政策", "source": policy.get("source", ""),
                          "note": "用户项目表达政策：满足或优于要求均表示为无偏离，原技术数值与证据保留"}
                j["verdict"] = "无偏离"
                j["deviation_policy_applied"] = copy.deepcopy(effect)
                rec.update(rule=effect["rule"], note=effect["note"], policy_source=effect["source"])
            policy_events.append(effect)
            policy_log.append(effect)
        rec["after"] = j["verdict"]
        for key in ("before", "r7_after", "r8_after"):
            rec[key + "_vocab"] = "无偏离" if rec.get(key) == "响应" else rec.get(key)
        if rec.get("v8") == "响应":
            rec["v8"] = "无偏离"
        j["r10_excluded"] = False
        exclusion = {"id": j["id"], "device_seq": int(j["device_seq"]), "verdict": j["verdict"],
                     "v8": j.get("v8_deviation"), "excluded": False, "reason": None}
        rows.append(rec)
        exclusions.append(exclusion)
        trace.append({"type": "judgement", "id": j["id"], "device_seq": int(j["device_seq"]),
                      "input_verdict": before, "final_verdict": j["verdict"],
                      "base": base, "intermediate": intermediate, "legacy_row": rec,
                      "review_checks": checks,
                      "review_application": {"candidate_count": len(candidates), "matched_count": len(valid),
                                             "applied": applied_index is not None, "decision_index": applied_index},
                      "policy_events": policy_events, "exclusion": exclusion})
    for i in range(len(review_rows)):
        if i not in used:
            unmatched = {"decision_index": i, "matched": False, "reason": "未找到对应的设备及原文条款"}
            review_log.append(unmatched)
            trace.append({"type": "unmatched_review", **unmatched})
    return {"judgements": js, "trace": trace,
            "summary": _summary(rows, exclusions, review_log, policy, policy_log, js)}

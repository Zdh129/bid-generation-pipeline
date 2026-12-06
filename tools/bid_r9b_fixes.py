"""可追溯的项目人工复核层：条款与实际证据严格匹配后才应用，不修改判定底稿。"""
from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import bid_r7_fixes as R7
import bid_r8_fixes as R8
from repo_paths import load_paths, load_project

ROOT = Path(__file__).resolve().parents[1]
TENDER_PDF = ""
ATT3 = ""
R9_CHANGES = {}
R9B_REVERT = set()
EV, COMMIT = {}, {}
LOG: list[dict] = []
REVIEW_LOG: list[dict] = []
POLICY_LOG: list[dict] = []
POLICY_STATE: dict = {}
COMMIT_LOG: list[dict] = []
VOCAB = {"changed": True, "pending": []}


def _fields() -> dict:
    project = load_project(ROOT)
    sources = project.get("project_sources") or {}
    return {key: {"value": project[key], **sources.get(key, {})} for key in ("addressee", "delivery", "warranty")}


FILLED = _fields()


def cite(key):
    source = _fields()[key]
    # 没有实际出处时不制造页码。
    return f"（依据《{Path(source['file']).name}》第{source['page']}页）" if source.get("file") and source.get("page") else ""


def _normal(text):
    return " ".join(str(text or "").split())


def _load_reviews() -> list[dict]:
    project = load_project(ROOT)
    spec = project.get("reviewed_decisions", "work/reviewed_decisions.json")
    if isinstance(spec, list):
        rows = spec
    else:
        path = Path(spec)
        path = path if path.is_absolute() else ROOT / path
        if not path.is_file():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data.get("decisions") if isinstance(data, dict) else data
    if not isinstance(rows, list) or any(not isinstance(x, dict) for x in rows):
        raise ValueError("reviewed_decisions 必须是decisions对象列表")
    return rows


def _evidence_signature(e):
    return (str(e.get("file") or ""), str(e.get("page") or ""), _normal(e.get("snippet")))


def _source_path(file: str) -> Path | None:
    path = Path(file)
    if path.is_file():
        return path
    if (ROOT / path).is_file():
        return ROOT / path
    att = Path(load_paths(ROOT).get("attachments_dir", ROOT / "data"))
    # 仅文件名时要求附件树中存在且唯一，避免同名文件混接。
    matches = list(att.rglob(path.name)) if not path.is_absolute() and att.is_dir() else []
    return matches[0] if len(matches) == 1 and matches[0].is_file() else None


def _source_exists(file: str) -> bool:
    return _source_path(file) is not None


def review_matches(j: dict, review: dict) -> tuple[bool, str]:
    if int(review.get("device_seq", -1)) != int(j["device_seq"]):
        return False, "设备序号不一致"
    if _normal(review.get("req_text")) != _normal(j.get("req_text")):
        return False, "招标条款原文不一致"
    if review.get("id") is not None and review["id"] != j.get("id"):
        return False, "条款标识不一致"
    if review.get("status") != "approved" or not all(_normal(review.get(k)) for k in ("reviewed_by", "reviewed_at", "reason")):
        return False, "缺少明确批准状态或复核人、时间、理由"
    if review.get("verdict") not in ("响应", "无偏离", "正偏离", "负偏离", "待确认"):
        return False, "复核结论不合法"
    evidence = review.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return False, "复核记录没有可核验的证据来源"
    current = {_evidence_signature(e): e for e in j.get("evidence") or []}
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
        path = _source_path(str(source.get("source_path") or file))
        if path is None:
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


def apply_overlay(judgements: list[dict]) -> list[dict]:
    js = R8.apply_overlay(judgements)
    reviews = _load_reviews()
    policy = load_project(ROOT).get("deviation_policy") or {}
    LOG.clear(); REVIEW_LOG.clear(); POLICY_LOG.clear(); POLICY_STATE.clear()
    POLICY_STATE.update(copy.deepcopy(policy))
    used = set()
    for j, base_log in zip(js, R8.LOG):
        rec = {**base_log, "r8_after": base_log["after"]}
        # 同设备同原文或同id才视为该行的复核申请，不按设备行号自动套历史结论。
        candidates = [(i, r) for i, r in enumerate(reviews)
                      if int(r.get("device_seq", -1)) == int(j["device_seq"])
                      and (r.get("id") == j.get("id") or _normal(r.get("req_text")) == _normal(j.get("req_text")))]
        if candidates:
            valid = []
            for i, review in candidates:
                used.add(i)
                matched, why = review_matches(j, review)
                REVIEW_LOG.append({"id": j["id"], "decision_index": i, "matched": matched, "reason": why})
                if matched:
                    valid.append(review)
            if len(candidates) == 1 and len(valid) == 1:
                review = valid[0]
                j["verdict"] = review["verdict"]
                j["r7_rule"], j["r7_note"] = "项目人工复核", review["reason"]
                j["reviewed_decision"] = copy.deepcopy(review)
            else:
                j["verdict"] = "待确认"
                j["r7_rule"], j["r7_note"] = "复核匹配失败", "人工复核来源未匹配或记录有歧义，需重新确认"
            rec.update(after=j["verdict"], rule=j["r7_rule"], note=j["r7_note"])
        if j.get("verdict") == "响应":
            j["verdict"] = "无偏离"
        # 本项目经用户确认的表达口径只合并自动正偏，不改变证据值、真实
        # 不足、来源冲突或严格匹配的逐条复核结论；不依赖任何对照表行号。
        if policy.get("positive_as_no_deviation") is True and j.get("verdict") == "正偏离":
            if j.get("reviewed_decision") or j.get("source_conflict") or j.get("needs_project_confirmation"):
                POLICY_LOG.append({"id": j["id"], "applied": False,
                                   "reason": "逐条复核优先或证据仍有冲突待确认"})
            else:
                effect = {"id": j["id"], "applied": True, "before": "正偏离", "after": "无偏离",
                          "rule": "项目偏离表达政策", "source": policy.get("source", ""),
                          "note": "用户项目表达政策：满足或优于要求均表示为无偏离，原技术数值与证据保留"}
                j["verdict"] = "无偏离"
                j["deviation_policy_applied"] = copy.deepcopy(effect)
                POLICY_LOG.append(effect)
                rec.update(rule=effect["rule"], note=effect["note"], policy_source=effect["source"])
        rec["after"] = j["verdict"]
        for key in ("before", "r7_after", "r8_after"):
            rec[key + "_vocab"] = "无偏离" if rec.get(key) == "响应" else rec.get(key)
        if rec.get("v8") == "响应":
            rec["v8"] = "无偏离"
        LOG.append(rec)
    REVIEW_LOG.extend({"decision_index": i, "matched": False, "reason": "未找到对应的设备及原文条款"} for i in range(len(reviews)) if i not in used)
    VOCAB.update(changed=True, pending=[j["id"] for j in js if j.get("verdict") in ("待确认", "无证据待确认")])
    return js


def cite_with_note(base_cite):
    def cite_one(j):
        text = base_cite(j)
        if (j or {}).get("r7_rule") in ("项目人工复核", "复核匹配失败"):
            return f"〔{j['r7_rule']}〕{j['r7_note']}；{text}"
        return text
    return cite_one


def install(bid_r4_fixes_mod, bid_r2_helpers_mod):
    if getattr(bid_r4_fixes_mod.load_judgement_index, "_project_review", False):
        return
    def load_with_overlay():
        data = json.loads(bid_r4_fixes_mod.JUDGE_JSON.read_text(encoding="utf-8"))
        by_dev = defaultdict(list)
        for j in apply_overlay(data["judgements"]):
            by_dev[int(j["device_seq"])].append(j)
        return {(seq, k): j for seq, rows in by_dev.items() for k, j in enumerate(rows, 1)}
    load_with_overlay._project_review = True
    bid_r4_fixes_mod.load_judgement_index = load_with_overlay
    bid_r2_helpers_mod.cite_evidence = cite_with_note(bid_r2_helpers_mod.cite_evidence)


def device_summary() -> dict[int, str]:
    counts = defaultdict(Counter)
    for row in LOG:
        label = "待确认" if row["after"] in ("待确认", "无证据待确认") else row["after"]
        counts[row["device_seq"]][label] += 1
    return {seq: "；".join(f"{k}{c[k]}项" for k in ("负偏离", "待确认", "正偏离") if c[k]) or "无偏离" for seq, c in counts.items()}


def summary() -> dict:
    reference = [row for row in LOG if row.get("v8") is not None]
    agree = lambda key: sum(row.get(key + "_vocab", row.get(key)) == row["v8"] for row in reference) if reference else None
    return {"n": len(LOG), "vocab_changed_to_无偏离": True, "pending_after": VOCAB["pending"],
            "dist_before": dict(Counter(r["before"] for r in LOG)), "dist_r7": dict(Counter(r["r7_after"] for r in LOG)),
            "dist_r8": dict(Counter(r["r8_after"] for r in LOG)), "dist_after": dict(Counter(r["after"] for r in LOG)),
            "by_rule": dict(Counter(r["rule"] for r in LOG if r["rule"])), "v8_reference_n": len(reference),
            "v8_agree_before": agree("before"), "v8_agree_r7": agree("r7_after"), "v8_agree_r8": agree("r8_after"), "v8_agree_after": agree("after"),
            "changed": [r for r in LOG if r["rule"]], "strict_check": [], "reviewed_decisions": REVIEW_LOG,
            "deviation_policy": POLICY_STATE, "deviation_policy_log": POLICY_LOG,
            "still_disagree": [r for r in reference if r["after"] != r["v8"]]}


def qualification_letter_r9():
    COMMIT_LOG.clear()
    rows = R8.qualification_letter()
    for i, (text, pending) in enumerate(rows, 1):
        COMMIT_LOG.append({"item": str(i), "class": "待公司确认" if pending else "项目已确认", "text": text})
    return [(text, "待公司确认" if pending else "项目已确认") for text, pending in rows]


def star_commit_text():
    text = load_project(ROOT).get("star_commitment") or R8.STAR_COMMIT
    return text, {"item": "3.4", "class": "项目确认文本" if load_project(ROOT).get("star_commitment") else "逐条响应为准", "text": text}

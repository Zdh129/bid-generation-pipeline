"""Exact identity, source, review and cross-project model boundaries."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import bid_model as bm


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def inputs(tmp_path, *, seq=3, title="甲设备", empty=False):
    source = [{"file": "official.pdf", "page": 2, "source_sha256": "b" * 64, "how": "text_layer"}]
    params = [] if empty else [{"n": "7.1", "index": 1, "star": True, "text": "量程：0-10mL。", "page": 2,
                                "sources": source, "group_path": [], "child_explicit_number": True},
                               {"n": "7.1", "index": 2, "star": False, "text": "功率：220W。", "page": 2,
                                "sources": source, "group_path": [], "child_explicit_number": True}]
    devices = [] if empty else [{"seq": seq, "name": title, "n_params": 2, "n_star": 1, "params": params,
                                "sources": source, "evidence_files": []}]
    req = {"devices": [{k: deepcopy(v) for k, v in d.items() if k not in {"params", "evidence_files"}} for d in devices],
           "tech_params": [], "star_clauses": [], "counts": {"tech_params": len(params), "star_params": int(not empty)},
           "structure": [], "business_qualification": [], "source": "digital_only"}
    judgements = []
    for p in params:
        identity = f"stable-{seq}-{p['index']}"
        req["tech_params"].append({"id": identity, "device_seq": seq, "device": title, "param_n": p["n"],
                                   **{k: deepcopy(v) for k, v in p.items() if k != "n"}})
        if p["star"]:
            req["star_clauses"].append({"id": "star-source-id", "cat": "技术★", "device_seq": seq, "device": title,
                "param_n": p["n"], **{k: deepcopy(v) for k, v in p.items() if k not in {"n", "index", "star"}}})
        judgements.append({"id": identity, "device_seq": seq, "device": title, "param_n": p["n"], "req_text": p["text"],
                           "star": p["star"], "verdict": "无证据待确认", "offered_text": None, "offered_components": [], "evidence": []})
    brands = {} if empty else {str(seq): {"seq": seq, "brand": "【待确认】", "model": "【待确认】", "reference_answer_used": False}}
    for name, data in (("requirements.json", req), ("devices.json", devices),
                       ("deviation_judgements.json", {"judgements": judgements}), ("r9/brand_model_r9.json", brands)):
        write_json(tmp_path / name, data)
    result = {"judgements": deepcopy(judgements), "trace": [], "summary": {"count": len(judgements)}}
    return {"requirements": req, "devices": devices, "raw": judgements, "brands": brands, "result": result}


def assemble(tmp_path, data, project=None):
    return bm.assemble_model(tmp_path, project or {}, data["result"], input_fingerprint="a" * 64)


def resign(model):
    """Rehash an intentionally malformed snapshot to exercise semantic checks."""
    model["provenance"]["model_content_sha256"] = bm._content_digest(model)


def event(j, *, applied=False, candidates=0, matched=0):
    return {"type": "judgement", "id": j["id"], "device_seq": j["device_seq"], "input_verdict": "无证据待确认",
            "final_verdict": j["verdict"], "review_checks": [],
            "review_application": {"candidate_count": candidates, "matched_count": matched, "applied": applied,
                                   "decision_index": 0 if applied else None}}


def test_roundtrip_exact_snapshots_and_judgement_fields(tmp_path):
    data = inputs(tmp_path)
    model = assemble(tmp_path, data, {"bidder_name": "独立主体甲", "entity_profile": {"legal_name": "甲"}})
    assert bm.devices_for_render(model) == data["devices"]
    assert bm.requirements_for_render(model) == data["requirements"]
    assert bm.brands_for_render(model) == data["brands"]
    assert bm.judgement_index(model) == {(3, i): j for i, j in enumerate(data["raw"], 1)}
    assert all(c["review"]["status"] == "unreviewed" for c in model["clauses"])
    write_json(tmp_path / "model.json", model)
    assert bm.load_model(tmp_path / "model.json", expected_fingerprint="a" * 64) == model


def test_reordered_judgements_and_same_original_number_join_by_id(tmp_path):
    data = inputs(tmp_path)
    data["result"]["judgements"].reverse()
    model = assemble(tmp_path, data)
    assert bm.judgement_index(model)[(3, 1)]["req_text"] == "量程：0-10mL。"
    assert bm.judgement_index(model)[(3, 2)]["req_text"] == "功率：220W。"
    assert [c["original_n"] for c in model["clauses"]] == ["7.1", "7.1"]


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "unknown", "wrong_text", "wrong_number", "wrong_star", "wrong_device", "wrong_index"])
def test_judgements_must_exactly_cover_and_bind_identity(tmp_path, mutation):
    data = inputs(tmp_path)
    rows = data["result"]["judgements"]
    if mutation == "missing": rows.pop()
    elif mutation == "duplicate": rows.append(deepcopy(rows[0]))
    elif mutation == "unknown": rows[0]["id"] = "unrelated"
    elif mutation == "wrong_text": rows[0]["req_text"] = "量程：0-20mL。"
    elif mutation == "wrong_number": rows[0]["param_n"] = "7.2"
    elif mutation == "wrong_star": rows[0]["star"] = False
    elif mutation == "wrong_device": rows[0]["device_seq"] = 8
    elif mutation == "wrong_index": rows[0]["index"] = 2
    with pytest.raises(bm.BidModelError): assemble(tmp_path, data)


@pytest.mark.parametrize("mutation", ["source", "index", "star_coverage"])
def test_requirement_and_device_sources_cannot_silently_diverge(tmp_path, mutation):
    data = inputs(tmp_path)
    if mutation == "source": data["requirements"]["tech_params"][0]["sources"][0]["page"] = 9
    elif mutation == "index": data["devices"][0]["params"][1]["index"] = 1
    else: data["requirements"]["star_clauses"] = []
    write_json(tmp_path / "requirements.json", data["requirements"])
    write_json(tmp_path / "devices.json", data["devices"])
    with pytest.raises(bm.BidModelError): assemble(tmp_path, data)


def test_unknown_or_rejected_review_cannot_be_applied(tmp_path):
    data = inputs(tmp_path)
    j = data["result"]["judgements"][0]
    j["verdict"] = "无偏离"
    j["reviewed_decision"] = {"status": "rejected"}
    data["result"]["trace"] = [event(x, applied=x is j, candidates=int(x is j), matched=int(x is j)) for x in data["result"]["judgements"]]
    data["result"]["trace"][0]["review_checks"] = [{"id": j["id"], "decision_index": 0, "matched": True, "reason": "错误应用申请"}]
    with pytest.raises(bm.BidModelError, match="未知或拒绝"): assemble(tmp_path, data)


def test_matched_review_alone_is_not_approval(tmp_path):
    data = inputs(tmp_path)
    for j in data["result"]["judgements"]:
        j["verdict"] = "待确认"
    data["result"]["trace"] = [event(j, candidates=2, matched=2) for j in data["result"]["judgements"]]
    for e in data["result"]["trace"]:
        e["review_checks"] = [{"id": e["id"], "decision_index": i, "matched": True, "reason": "来源通过但多候选"} for i in (0, 1)]
    model = assemble(tmp_path, data)
    assert all(c["review"]["status"] == "not_applied" for c in model["clauses"])
    data["result"]["judgements"][0]["verdict"] = "无偏离"
    data["result"]["trace"][0]["final_verdict"] = "无偏离"
    with pytest.raises(bm.BidModelError, match="不能升级"): assemble(tmp_path, data)


def test_explicit_unique_approved_review_is_preserved_without_reverification(tmp_path):
    data = inputs(tmp_path)
    j = data["result"]["judgements"][0]
    j["verdict"] = "负偏离"
    j["reviewed_decision"] = {"status": "approved", "reviewed_by": "本机测试", "reason": "测试记录"}
    data["result"]["trace"] = [event(x, applied=x is j, candidates=int(x is j), matched=int(x is j)) for x in data["result"]["judgements"]]
    data["result"]["trace"][0]["review_checks"] = [{"id": j["id"], "decision_index": 0, "matched": True, "reason": "来源校验由决策引擎完成"}]
    model = assemble(tmp_path, data)
    assert model["clauses"][0]["review"]["status"] == "applied"
    assert bm.judgement_index(model)[(3, 1)] == j


def test_review_check_cannot_be_borrowed_from_another_clause(tmp_path):
    data = inputs(tmp_path)
    j = data["result"]["judgements"][0]
    j["verdict"] = "负偏离"
    j["reviewed_decision"] = {"status": "approved"}
    data["result"]["trace"] = [event(x, applied=x is j, candidates=int(x is j), matched=int(x is j)) for x in data["result"]["judgements"]]
    data["result"]["trace"][0]["review_checks"] = [{"id": "another-clause", "decision_index": 0, "matched": True, "reason": "其他条款的记录"}]
    with pytest.raises(bm.BidModelError, match="其他条款"): assemble(tmp_path, data)


def test_empty_project_and_second_project_have_no_old_devices_or_names(tmp_path):
    first = inputs(tmp_path / "first")
    a = assemble(tmp_path / "first", first, {"bidder_name": "甲主体"})
    empty = inputs(tmp_path / "empty", empty=True)
    e = assemble(tmp_path / "empty", empty)
    assert bm.devices_for_render(e) == [] and bm.judgement_index(e) == {} and bm.brands_for_render(e) == {}
    second = inputs(tmp_path / "second", seq=9, title="乙设备")
    b = assemble(tmp_path / "second", second, {"bidder_name": "乙主体"})
    assert set(bm.judgement_index(b)) == {(9, 1), (9, 2)}
    assert "甲主体" not in json.dumps(b, ensure_ascii=False) and "甲设备" not in json.dumps(b, ensure_ascii=False)
    b["project_snapshot"]["bidder_name"] = "外部修改"
    assert a["project_snapshot"]["bidder_name"] == "甲主体"


def test_schema_fingerprint_and_digest_are_enforced_on_load(tmp_path):
    data = inputs(tmp_path)
    model = assemble(tmp_path, data)
    path = tmp_path / "model.json"
    write_json(path, model)
    with pytest.raises(bm.BidModelError, match="输入指纹"): bm.load_model(path, expected_fingerprint="c" * 64)
    changed = deepcopy(model); changed["clauses"][0]["text"] = "篡改正文"; write_json(path, changed)
    with pytest.raises(bm.BidModelError, match="内容指纹"): bm.load_model(path)
    changed = deepcopy(model); changed["unknown"] = True; resign(changed); write_json(path, changed)
    with pytest.raises(bm.BidModelError, match="schema错误"): bm.load_model(path)
    changed = deepcopy(model); changed["schema_version"] = "9.0.0"; resign(changed); write_json(path, changed)
    with pytest.raises(bm.BidModelError, match="schema错误"): bm.load_model(path)


def test_rehashed_snapshot_still_cannot_override_body_from_metadata(tmp_path):
    data = inputs(tmp_path); model = assemble(tmp_path, data)
    model["clauses"][0]["presentation"]["text"] = "覆盖正文"
    resign(model)
    with pytest.raises(bm.BidModelError, match="不能覆盖"): bm.validate_model(model)


@pytest.mark.skipif(not os.environ.get("BID_MODEL_REAL_WORK"), reason="真实工作目录仅显式指定时读取")
def test_real_inputs_roundtrip_without_any_semantic_or_source_change():
    work = Path(os.environ["BID_MODEL_REAL_WORK"])
    raw = json.loads((work / "deviation_judgements.json").read_text())["judgements"]
    model = bm.assemble_model(work, {}, {"judgements": raw, "trace": [], "summary": {}}, input_fingerprint="a" * 64)
    assert bm.devices_for_render(model) == json.loads((work / "devices.json").read_text())
    assert bm.requirements_for_render(model) == json.loads((work / "requirements.json").read_text())
    assert bm.brands_for_render(model) == json.loads((work / "r9/brand_model_r9.json").read_text())
    assert {j["id"]: j for j in bm.judgement_index(model).values()} == {j["id"]: j for j in raw}

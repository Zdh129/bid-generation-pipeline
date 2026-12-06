"""Versioned, exact-identity tender data contract; no reference answer inputs."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

VERSION = "1.0.0"
SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "bid-model.schema.json"
CORE_PARAM = {"n", "index", "text", "star", "sources"}
CORE_REQUIREMENT = {"id", "device_seq", "device", "param_n", "index", "text", "star", "sources"}
CORE_STAR = {"device_seq", "device", "param_n", "text", "sources"}
PENDING = {"待确认", "无证据待确认"}


class BidModelError(ValueError):
    pass


def _canonical(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise BidModelError("模型输入必须为有限数值的JSON数据") from exc


def _digest(value):
    return hashlib.sha256(_canonical(value)).hexdigest()


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BidModelError(f"无法读取模型输入：{path.name}") from exc


def _unique(records, key, label):
    if not isinstance(records, list):
        raise BidModelError(f"{label}必须是对象列表")
    out = {}
    for record in records:
        if not isinstance(record, dict):
            raise BidModelError(f"{label}必须是对象列表")
        identity = record.get(key)
        valid = (isinstance(identity, int) and not isinstance(identity, bool) and identity > 0) if key in {"seq", "index"} else (isinstance(identity, str) and bool(identity))
        if not valid or identity in out:
            raise BidModelError(f"{label}存在缺失或重复{key}")
        out[identity] = record
    return out


def _assert_judgement(j, clause, label):
    if any(j.get(key) != expected for key, expected in (
        ("id", clause["id"]), ("device_seq", clause["device_seq"]),
        ("param_n", clause["original_n"]), ("req_text", clause["text"]), ("star", clause["star"]))):
        raise BidModelError(f"{label}条款身份/原文/原编号/星标不一致：{clause['id']}")
    if "index" in j and j["index"] != clause["index"]:
        raise BidModelError(f"{label}显式index不一致：{clause['id']}")


def _review(effective, trace):
    checks = deepcopy((trace or {}).get("review_checks", []))
    application = deepcopy((trace or {}).get("review_application"))
    reviewed = effective.get("reviewed_decision")
    if not isinstance(checks, list) or any(not isinstance(c, dict) for c in checks) or application is not None and not isinstance(application, dict):
        raise BidModelError("复核轨迹格式不合法")
    if checks and not application:
        raise BidModelError("复核校验记录缺少应用状态，不能推定批准")
    if any(check.get("id") != effective.get("id") for check in checks):
        raise BidModelError("复核校验记录指向其他条款")
    if application and (application.get("candidate_count") != len(checks)
                        or application.get("matched_count") != sum(c.get("matched") is True for c in checks)):
        raise BidModelError("复核候选/匹配统计与逐项轨迹不一致")
    if reviewed is not None:
        if not isinstance(reviewed, dict) or reviewed.get("status") != "approved":
            raise BidModelError("未知或拒绝审核不能标记为已应用复核")
        if not application or application.get("applied") is not True:
            raise BidModelError("已应用复核缺少决策引擎的唯一应用记录")
    if application and application.get("applied") is True:
        if (reviewed is None or application.get("candidate_count") != 1 or application.get("matched_count") != 1
                or not isinstance(application.get("decision_index"), int)
                or isinstance(application.get("decision_index"), bool)):
            raise BidModelError("复核应用记录不是唯一匹配的明确批准")
        matches = [r for r in checks if r.get("matched") is True and r.get("decision_index") == application["decision_index"]]
        if len(matches) != 1:
            raise BidModelError("复核应用记录缺少对应的唯一来源校验")
        status = "applied"
    elif application and application.get("candidate_count", 0) > 0:
        if effective.get("verdict") not in PENDING:
            raise BidModelError("未通过或有歧义的审核不能升级判定")
        status = "not_applied"
    else:
        status = "unreviewed"
    return {"status": status, "checks": checks, "application": application}


def _source_manifest(value):
    registry, known_hashes = {}, {}
    def visit(node):
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            name = node.get("source_file") or node.get("file")
            if isinstance(name, str) and name and "source_sha256" in node:
                digest = node.get("source_sha256")
                if digest:
                    previous = known_hashes.setdefault(name, digest)
                    if previous != digest:
                        raise BidModelError(f"同一来源路径存在冲突SHA256：{name}")
                key = (name, digest)
                entry = registry.setdefault(key, {"source_file": name, "source_sha256": digest, "pages": set()})
                page = node.get("page")
                if isinstance(page, int) and not isinstance(page, bool) and page > 0:
                    entry["pages"].add(page)
                for item in node.get("pages", []) if isinstance(node.get("pages"), list) else []:
                    number = item.get("page") if isinstance(item, dict) else item
                    if isinstance(number, int) and not isinstance(number, bool) and number > 0:
                        entry["pages"].add(number)
            for item in node.values():
                visit(item)
    visit(value)
    return [{**item, "pages": sorted(item["pages"])} for _, item in sorted(registry.items(), key=lambda pair: (pair[0][0], pair[0][1] or ""))]


def assemble_model(work_dir, project, effective_result, *, input_fingerprint):
    """Join only explicit IDs/indexes; never infer judgement identity by list order."""
    work_dir = Path(work_dir)
    paths = {name: work_dir / name for name in ("requirements.json", "devices.json", "deviation_judgements.json")}
    brand_path = work_dir / "r9" / "brand_model_r9.json"
    if brand_path.is_file():
        paths["r9/brand_model_r9.json"] = brand_path
    # Hash the exact bytes parsed below, rather than re-reading changing files
    # after assembly and accidentally fingerprinting a different snapshot.
    try:
        snapshots = {name: path.read_bytes() for name, path in paths.items()}
        values = {name: json.loads(blob) for name, blob in snapshots.items()}
    except (OSError, ValueError) as exc:
        raise BidModelError("模型输入文件缺失或JSON格式不合法") from exc
    requirements, devices = values["requirements.json"], values["devices.json"]
    raw_data = values["deviation_judgements.json"]
    raw_rows = raw_data.get("judgements") if isinstance(raw_data, dict) else raw_data
    if not isinstance(requirements, dict) or not isinstance(devices, list) or not isinstance(raw_rows, list):
        raise BidModelError("requirements/devices/raw judgements格式不合法")
    if not isinstance(effective_result, dict) or not isinstance(effective_result.get("judgements"), list):
        raise BidModelError("effective_result必须包含judgements列表")
    if not isinstance(effective_result.get("trace"), list) or not isinstance(effective_result.get("summary"), dict):
        raise BidModelError("effective_result必须显式包含trace列表及summary对象")
    req_rows = requirements.get("tech_params", [])
    if not isinstance(req_rows, list):
        raise BidModelError("tech_params必须是列表")
    req_by_id = _unique(req_rows, "id", "招标条款")
    device_by_seq = _unique(devices, "seq", "设备")
    raw_by_id = _unique(raw_rows, "id", "原始判定")
    effective_by_id = _unique(effective_result["judgements"], "id", "有效判定")
    if set(req_by_id) != set(raw_by_id) or set(req_by_id) != set(effective_by_id):
        raise BidModelError("原始/有效判定必须唯一且完整覆盖招标条款ID")
    req_devices = _unique(requirements.get("devices", []), "seq", "招标设备")
    if set(req_devices) != set(device_by_seq):
        raise BidModelError("requirements与devices设备覆盖不一致")
    trace = deepcopy(effective_result.get("trace", []))
    if not isinstance(trace, list):
        raise BidModelError("decision trace必须是列表")
    trace_by_id = _unique([r for r in trace if isinstance(r, dict) and r.get("type") == "judgement"], "id", "决策轨迹")
    if trace_by_id and set(trace_by_id) != set(req_by_id):
        raise BidModelError("决策轨迹条款覆盖不一致")
    brands = values.get("r9/brand_model_r9.json", {})
    if not isinstance(brands, dict) or set(brands) - {str(seq) for seq in device_by_seq}:
        raise BidModelError("品牌型号包含未知设备或格式不合法")
    by_key, clauses, normalized_devices = {}, [], []
    for requirement in req_rows:
        key = (requirement.get("device_seq"), requirement.get("index"))
        if key in by_key:
            raise BidModelError("招标条款设备/index重复")
        by_key[key] = requirement
    consumed = set()
    for device in devices:
        seq, name = device["seq"], device.get("name")
        if req_devices[seq].get("name") != name:
            raise BidModelError("招标设备清单与设备名称不一致")
        params = device.get("params", [])
        if not isinstance(params, list):
            raise BidModelError("设备params必须是列表")
        params_by_index = _unique(params, "index", "设备参数")
        if set(params_by_index) != set(range(1, len(params) + 1)):
            raise BidModelError("设备参数必须显式包含连续唯一index")
        ids = []
        for index in sorted(params_by_index):
            param = params_by_index[index]
            requirement = by_key.get((seq, index))
            if requirement is None or any(requirement.get(key) != param.get(other) for key, other in
                    (("param_n", "n"), ("text", "text"), ("star", "star"), ("sources", "sources"))):
                raise BidModelError(f"设备参数与招标条款原文/编号/星标/来源不一致：{seq}#{index}")
            if requirement.get("device") != name:
                raise BidModelError("设备名称与条款设备名称不一致")
            shared = (set(param) & set(requirement)) - {"index", "text", "star", "sources"}
            if any(param[key] != requirement[key] for key in shared):
                raise BidModelError("参数呈现元数据与招标来源不一致")
            identity = requirement["id"]
            clause = {"id": identity, "device_seq": seq, "index": index, "original_n": deepcopy(param["n"]),
                "text": param["text"], "star": param["star"], "sources": deepcopy(param.get("sources", [])),
                "presentation": {key: deepcopy(value) for key, value in param.items() if key not in CORE_PARAM},
                "requirement_metadata": {key: deepcopy(value) for key, value in requirement.items() if key not in CORE_REQUIREMENT},
                "requirement_star_metadata": None, "raw": deepcopy(raw_by_id[identity]), "effective": deepcopy(effective_by_id[identity])}
            _assert_judgement(clause["raw"], clause, "原始判定")
            _assert_judgement(clause["effective"], clause, "有效判定")
            event = trace_by_id.get(identity)
            if event and (event.get("device_seq") != seq or event.get("final_verdict") != clause["effective"].get("verdict")
                          or event.get("input_verdict") != clause["raw"].get("verdict")):
                raise BidModelError("决策轨迹与原始/有效判定不一致")
            clause["review"] = _review(clause["effective"], event)
            clauses.append(clause); ids.append(identity); consumed.add(identity)
        normalized_devices.append({"seq": seq, "name": name, "clause_ids": ids,
            "metadata": {k: deepcopy(v) for k, v in device.items() if k not in {"seq", "name", "params"}},
            "requirement_metadata": {k: deepcopy(v) for k, v in req_devices[seq].items() if k not in {"seq", "name"}},
            "brand_model": deepcopy(brands.get(str(seq)))})
    if consumed != set(req_by_id):
        raise BidModelError("招标条款含未知设备或未被参数覆盖")
    star_order = []
    star_rows = requirements.get("star_clauses", [])
    _unique(star_rows, "id", "原星标清单")
    for item in star_rows:
        matches = [c for c in clauses if c["star"] and all(item.get(key) == c[field] for key, field in
            (("device_seq", "device_seq"), ("param_n", "original_n"), ("text", "text"), ("sources", "sources")))]
        if len(matches) != 1 or matches[0]["id"] in star_order:
            raise BidModelError("星标清单必须唯一匹配实际星标条款")
        matches[0]["requirement_star_metadata"] = {k: deepcopy(v) for k, v in item.items() if k not in CORE_STAR}
        star_order.append(matches[0]["id"])
    if set(star_order) != {c["id"] for c in clauses if c["star"]}:
        raise BidModelError("星标清单覆盖不完整")
    model = {"schema_version": VERSION, "model_kind": "BidModel", "project_snapshot": deepcopy(project),
        "devices": normalized_devices, "clauses": clauses,
        "requirements_meta": {k: deepcopy(v) for k, v in requirements.items() if k not in {"devices", "tech_params", "star_clauses"}},
        "requirement_order": [r["id"] for r in req_rows], "star_order": star_order,
        "decision": {"trace": trace, "summary": deepcopy(effective_result.get("summary", {})),
            "judgement_order": [j["id"] for j in effective_result["judgements"]],
            "metadata": {k: deepcopy(v) for k, v in effective_result.items() if k not in {"judgements", "trace", "summary"}}},
        "provenance": {"input_fingerprint": input_fingerprint, "artifact_sha256": {name: hashlib.sha256(blob).hexdigest() for name, blob in snapshots.items()},
            "project_sha256": _digest(project), "decision_sha256": _digest(effective_result), "source_manifest": [],
            "source_fingerprint": "", "model_content_sha256": ""}}
    model["provenance"]["source_manifest"] = _source_manifest({k: v for k, v in model.items() if k != "provenance"})
    model["provenance"]["source_fingerprint"] = _digest(model["provenance"]["source_manifest"])
    model["provenance"]["model_content_sha256"] = _content_digest(model)
    validate_model(model)
    return model


def _content_digest(model):
    value = deepcopy(model)
    value["provenance"].pop("model_content_sha256", None)
    return _digest(value)


def validate_model(model):
    """Validate schema, exact coverage and fingerprints without granting review."""
    schema = _read(SCHEMA_PATH)
    errors = sorted(Draft202012Validator(schema).iter_errors(model), key=lambda e: str(list(e.absolute_path)))
    if errors:
        error = errors[0]
        raise BidModelError(f"BidModel schema错误 {list(error.absolute_path)}: {error.message}")
    provenance = model["provenance"]
    if _content_digest(model) != provenance["model_content_sha256"]:
        raise BidModelError("BidModel内容指纹不匹配")
    if _digest(model["project_snapshot"]) != provenance["project_sha256"]:
        raise BidModelError("项目快照指纹不匹配")
    manifest = _source_manifest({k: v for k, v in model.items() if k != "provenance"})
    if manifest != provenance["source_manifest"] or _digest(manifest) != provenance["source_fingerprint"]:
        raise BidModelError("来源清单指纹不匹配")
    clauses = _unique(model["clauses"], "id", "模型条款")
    from display_responses import validate_segments
    for clause in clauses.values():validate_segments(clause['effective'],required_sources=clause['sources'])
    devices = _unique(model["devices"], "seq", "模型设备")
    order = model["requirement_order"]
    if {"devices", "tech_params", "star_clauses"} & set(model["requirements_meta"]):
        raise BidModelError("招标元数据不能覆盖设备/条款正文")
    if len(set(order)) != len(order) or set(order) != set(clauses):
        raise BidModelError("模型条款顺序清单覆盖不完整或重复")
    covered, keys = set(), set()
    for device in model["devices"]:
        if ({"seq", "name", "params"} & set(device["metadata"]) or {"seq", "name"} & set(device["requirement_metadata"])):
            raise BidModelError("设备元数据不能覆盖模型身份或params")
        if device["brand_model"] is not None and "seq" in device["brand_model"] and device["brand_model"]["seq"] != device["seq"]:
            raise BidModelError("品牌型号关联到错误设备")
        ids = device["clause_ids"]
        if len(set(ids)) != len(ids):
            raise BidModelError("设备条款ID重复")
        for index, identity in enumerate(ids, 1):
            clause = clauses.get(identity)
            if not clause or clause["device_seq"] != device["seq"] or clause["index"] != index or identity in covered:
                raise BidModelError("设备条款ID/index覆盖不一致")
            covered.add(identity); keys.add((device["seq"], index))
        for metadata in (device["metadata"], device["requirement_metadata"]):
            if "n_params" in metadata and metadata["n_params"] != len(ids):
                raise BidModelError("设备参数统计不一致")
            if "n_star" in metadata and metadata["n_star"] != sum(clauses[i]["star"] for i in ids):
                raise BidModelError("设备星标统计不一致")
    if covered != set(clauses):
        raise BidModelError("模型存在未被设备覆盖的条款")
    events = _unique([r for r in model["decision"]["trace"] if r.get("type") == "judgement"], "id", "决策轨迹")
    if events and set(events) != set(clauses):
        raise BidModelError("决策轨迹条款覆盖不一致")
    for clause in clauses.values():
        if (CORE_PARAM & set(clause["presentation"]) or CORE_REQUIREMENT & set(clause["requirement_metadata"])
                or clause["requirement_star_metadata"] is not None and CORE_STAR & set(clause["requirement_star_metadata"])):
            raise BidModelError("条款元数据不能覆盖原文/身份/来源")
        if any(clause["presentation"][key] != clause["requirement_metadata"][key]
               for key in set(clause["presentation"]) & set(clause["requirement_metadata"])):
            raise BidModelError("条款呈现元数据与招标来源不一致")
        star_metadata = clause["requirement_star_metadata"]
        if star_metadata is not None and any(star_metadata[key] != clause["presentation"][key]
                for key in set(star_metadata) & set(clause["presentation"])):
            raise BidModelError("星标呈现元数据与原条款不一致")
        _assert_judgement(clause["raw"], clause, "原始判定")
        _assert_judgement(clause["effective"], clause, "有效判定")
        if clause["device_seq"] not in devices or clause["review"] != _review(clause["effective"], events.get(clause["id"])):
            raise BidModelError("条款设备或审核状态不一致")
        event = events.get(clause["id"])
        if event and (event.get("device_seq") != clause["device_seq"] or event.get("input_verdict") != clause["raw"]["verdict"]
                      or event.get("final_verdict") != clause["effective"]["verdict"]):
            raise BidModelError("模型决策轨迹与判定不一致")
    stars = model["star_order"]
    if len(set(stars)) != len(stars) or set(stars) != {c["id"] for c in clauses.values() if c["star"]}:
        raise BidModelError("模型星标覆盖不一致")
    if any((c["requirement_star_metadata"] is not None) != c["star"] for c in clauses.values()):
        raise BidModelError("星标元数据与语义星标不一致")
    counts = model["requirements_meta"].get("counts", {})
    if ("tech_params" in counts and counts["tech_params"] != len(clauses)
            or "star_params" in counts and counts["star_params"] != len(stars)):
        raise BidModelError("招标条款统计与模型覆盖不一致")
    decision = model["decision"]
    if set(decision["judgement_order"]) != set(clauses):
        raise BidModelError("有效决策顺序清单覆盖不完整")
    if {"judgements", "trace", "summary"} & set(decision["metadata"]):
        raise BidModelError("决策元数据不能覆盖决策正文")
    result = {**deepcopy(decision["metadata"]), "judgements": [clauses[i]["effective"] for i in decision["judgement_order"]],
              "trace": decision["trace"], "summary": decision["summary"]}
    if _digest(result) != provenance["decision_sha256"]:
        raise BidModelError("有效决策指纹不匹配")
    return model


def load_model(path, *, expected_fingerprint=None):
    model = validate_model(_read(Path(path)))
    if expected_fingerprint is not None and model["provenance"]["input_fingerprint"] != expected_fingerprint:
        raise BidModelError("BidModel生成输入指纹已过期，请重新装配")
    return model


def judgement_index(model):
    validate_model(model)
    return {(c["device_seq"], c["index"]): deepcopy(c["effective"]) for c in model["clauses"]}


def devices_for_render(model):
    validate_model(model)
    clauses = {c["id"]: c for c in model["clauses"]}
    return [{"seq": d["seq"], "name": d["name"], **deepcopy(d["metadata"]), "params": [
        {"n": deepcopy(clauses[i]["original_n"]), "index": clauses[i]["index"], "star": clauses[i]["star"],
         "text": clauses[i]["text"], **deepcopy(clauses[i]["presentation"]), "sources": deepcopy(clauses[i]["sources"])} for i in d["clause_ids"]]} for d in model["devices"]]


def requirements_for_render(model):
    validate_model(model)
    clauses = {c["id"]: c for c in model["clauses"]}
    names = {d["seq"]: d["name"] for d in model["devices"]}
    def fields(c):
        return {"device_seq": c["device_seq"], "device": names[c["device_seq"]], "param_n": deepcopy(c["original_n"]),
                "text": c["text"], "sources": deepcopy(c["sources"])}
    return {**deepcopy(model["requirements_meta"]),
        "devices": [{"seq": d["seq"], "name": d["name"], **deepcopy(d["requirement_metadata"])} for d in model["devices"]],
        "tech_params": [{"id": i, "index": clauses[i]["index"], "star": clauses[i]["star"], **fields(clauses[i]),
                         **deepcopy(clauses[i]["requirement_metadata"])} for i in model["requirement_order"]],
        "star_clauses": [{**fields(clauses[i]), **deepcopy(clauses[i]["requirement_star_metadata"])} for i in model["star_order"]]}


def brands_for_render(model):
    validate_model(model)
    return {str(d["seq"]): deepcopy(d["brand_model"]) for d in model["devices"] if d["brand_model"] is not None}

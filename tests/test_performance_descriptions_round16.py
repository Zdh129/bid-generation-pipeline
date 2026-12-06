"""Source summaries cannot round counts, replace titles or approve pending data."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from entity_sections import PENDING, _performance_values
from performance_descriptions import compose_contract_equipment_summary, integer_count


def observation():
    return {"kind": "model_then_manufacturer", "cells": {
        "产品名称": "测试设备", "规格型号": "MODEL-TEST", "生产厂家": "测试厂商",
        "数量": "1.00", "单位": "套"}}


@pytest.mark.parametrize("raw", [True, 1, 1.0, "1.5", "0", "-1", "1e1", "01", " 1", "1台"])
def test_counts_never_round_or_accept_typed_lookalikes(raw):
    with pytest.raises(ValueError):
        integer_count(raw)


def test_full_original_title_and_exact_source_model_are_retained():
    source = observation()
    before = deepcopy(source)
    assert compose_contract_equipment_summary("测试设备买卖合同", source) == (
        "测试设备买卖合同（测试设备，MODEL-TEST，测试厂商，1套）")
    assert source == before


def test_absent_printed_unit_requires_separate_grammatical_basis():
    source = observation()
    del source["cells"]["单位"]
    source["public_classifier"] = "台"
    with pytest.raises(ValueError):
        compose_contract_equipment_summary("合同", source)
    source.update(source_classifier=None, quantity_basis="数量1.00无单位；台仅作语法量词")
    assert compose_contract_equipment_summary("合同", source).endswith("1台）")
    assert source["source_classifier"] is None


def test_category_projection_is_finite_and_cannot_override_unknown_equipment():
    source = {"kind": "multiple_instrument_categories", "instrument_names_in_source_order": [
        {"page": 1, "group_number": 1, "raw_name": "非分析天平", "category": "分析天平"}]}
    with pytest.raises(ValueError):
        compose_contract_equipment_summary("合同", source)
    source["instrument_names_in_source_order"][0]["category"] = "非分析天平"
    assert compose_contract_equipment_summary("合同", source) == "合同（非分析天平）"


def test_reordered_inventory_is_rejected_and_nonexhaustive_summary_is_explicit():
    source = {"kind": "multiple_instrument_categories", "instrument_names_in_source_order": [
        {"page": 1, "group_number": i, "raw_name": name}
        for i, name in enumerate(["超微量分析天平", "台式PH计", "滴定仪", "卡尔费休水份仪", "电导率仪"], 1)]}
    assert compose_contract_equipment_summary("合同", source) == "合同（分析天平、pH计、滴定仪、卡尔费休水分仪等）"
    source["instrument_names_in_source_order"].reverse()
    with pytest.raises(ValueError):
        compose_contract_equipment_summary("合同", source)


def reviewed_record():
    return {"project_name": {
        "name_kind": "source_contract_title_with_equipment_summary",
        "value": compose_contract_equipment_summary("测试合同", observation()),
        "verification_status": "auto_passed",
        "original_contract_title": {"value": "测试合同", "verification_status": "auto_passed"},
        "source_descriptor": observation()}}


@pytest.mark.parametrize("field", ["top", "original"])
def test_pending_review_is_never_promoted_by_equipment_summary(field):
    record = reviewed_record()
    node = record["project_name"]
    if field == "original":
        node = node["original_contract_title"]
    node["verification_status"] = "unverified"
    values, missing = _performance_values(record)
    assert values[0] == PENDING and "project_name" in missing


def test_inconsistent_derived_cache_is_rejected_instead_of_rendered():
    record = reviewed_record()
    record["project_name"]["source_descriptor"]["cells"]["数量"] = "2"
    with pytest.raises(ValueError):
        _performance_values(record)

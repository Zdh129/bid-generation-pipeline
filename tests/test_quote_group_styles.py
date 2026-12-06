"""Source-bound presentation tests; fixtures contain no reference answers."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pymupdf
import pytest
from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from parse_att3_params import parse_att3
from quote_group_styles import (IDENTITY_KEYS, QuoteGroupStyleError,
                                load_group_styles, source_group_catalog)
from project_sections import QUOTE_HEADERS, append_quote_total, quote_data
from bid_r4_fixes import _audit_quote_table


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "official.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    lines = ["（一）测试设备甲", "配置清单：", "1.主机1台。", "2.电源线1套。",
             "（二）测试设备乙", "配置清单：", "1.主机2台。", "2.电源线2套。"]
    for index, text in enumerate(lines):
        page.insert_text((30, 40 + index * 24), text, fontname="china-s", fontsize=11)
    pdf.save(path)
    pdf.close()
    devices, *_ = parse_att3(path)
    assert len(devices) == 2 and all(len(d["params"]) == 2 for d in devices)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    for device in devices:
        for parameter in device["params"]:
            parameter["sources"] = [{"file": path.name, "source_sha256": digest, "page": parameter["page"]}]
    return tmp_path, path, devices, source_group_catalog(devices, tmp_path)


def plan(source, selections):
    root, _, _, catalog = source
    records = [{**{key: deepcopy(catalog[index][key]) for key in IDENTITY_KEYS}, "mode": mode}
               for index, mode in selections]
    path = root / "styles.json"
    path.write_text(json.dumps({"schema_version": "1.0.0", "styles": records}), encoding="utf-8")
    return path, records


def test_identical_labels_at_identical_local_offsets_do_not_cross_apply(source):
    root, _, devices, catalog = source
    assert catalog[0]["label_raw"] == catalog[1]["label_raw"]
    assert catalog[0]["page"] == catalog[1]["page"]
    assert catalog[0]["line_span"] == catalog[1]["line_span"]
    assert catalog[0]["source_page_line_span"] != catalog[1]["source_page_line_span"]
    path, _ = plan(source, [(0, "first_full_then_raw")])
    styles = load_group_styles(path, devices, root)
    rows, _ = quote_data(devices, {}, {}, {}, {"quote_placeholder": "____"}, group_styles=styles)
    assert rows[0][4] == "配置清单：1. 主机1台。"
    assert rows[1][4] == "2. 电源线1套。"
    assert rows[2][4] == "配置1 主机2台。"
    assert rows[3][4] == "配置2 电源线2套。"


def test_changed_original_hash_is_rejected_on_load_and_reuse(source):
    root, original, devices, _ = source
    path, _ = plan(source, [(0, "first_full_then_raw")])
    styles = load_group_styles(path, devices, root)
    original.write_bytes(original.read_bytes() + b"\nchanged original\n")
    with pytest.raises(QuoteGroupStyleError, match="SHA256"):
        load_group_styles(path, devices, root)
    with pytest.raises(QuoteGroupStyleError, match="SHA256"):
        quote_data(devices, {}, {}, {}, {"quote_placeholder": "____"}, group_styles=styles)


@pytest.mark.parametrize("field,value", [
    ("line_span", [2, 2]), ("source_page_line_span", [99, 99]),
    ("label_raw", "另一组配置清单："), ("source_sha256", "0" * 64)])
def test_wrong_group_identity_is_rejected(source, field, value):
    root, _, devices, _ = source
    path, records = plan(source, [(0, "first_full_then_raw")])
    records[0][field] = value
    path.write_text(json.dumps({"styles": records}), encoding="utf-8")
    with pytest.raises(QuoteGroupStyleError, match="未唯一匹配"):
        load_group_styles(path, devices, root)


def test_plan_cannot_carry_reference_body_or_unknown_modes(source):
    root, _, devices, _ = source
    path, records = plan(source, [(0, "first_full_then_raw")])
    records[0]["expected_text"] = "禁止的参考正文"
    path.write_text(json.dumps({"styles": records}), encoding="utf-8")
    with pytest.raises(QuoteGroupStyleError, match="正文或答案"):
        load_group_styles(path, devices, root)
    del records[0]["expected_text"]
    records[0]["mode"] = "copy_reference"
    path.write_text(json.dumps({"styles": records}), encoding="utf-8")
    with pytest.raises(QuoteGroupStyleError, match="不支持"):
        load_group_styles(path, devices, root)


def test_real_group_cannot_be_attached_to_another_devices_parameter(source):
    root, _, devices, _ = source
    changed = deepcopy(devices)
    changed[1]["params"][0]["group_path"] = deepcopy(devices[0]["params"][0]["group_path"])
    with pytest.raises(QuoteGroupStyleError, match="原PDF不符"):
        source_group_catalog(changed, root)


def test_first_child_must_match_original_parameter_membership(source):
    root, _, devices, _ = source
    changed = deepcopy(devices)
    assert changed[0]["params"][0]["group_path"][0]["first_child"] is True
    changed[0]["params"][0]["group_path"][0]["first_child"] = False
    with pytest.raises(QuoteGroupStyleError, match="原PDF不符"):
        source_group_catalog(changed, root)


def test_explicit_same_plan_is_used_by_render_and_post_save_audit(source):
    root, _, devices, _ = source
    path, _ = plan(source, [(0, "first_full_then_short"), (1, "first_full_then_raw")])
    styles = load_group_styles(path, devices, root)
    index = {(d["seq"], i): {"id": f"J{d['seq']}-{i}", "req_text": p["text"], "verdict": "待确认"}
             for d in devices for i, p in enumerate(d["params"], 1)}
    rows, _ = quote_data(devices, index, {}, {}, {"quote_placeholder": "____"}, group_styles=styles)
    doc = Document()
    table = doc.add_table(rows=1, cols=12)
    for cell, text in zip(table.rows[0].cells, QUOTE_HEADERS):
        cell.text = text
    for row in rows:
        for cell, text in zip(table.add_row().cells, row):
            cell.text = str(text)
    append_quote_total(table, {"quote_placeholder": "____"})
    assert _audit_quote_table(table, devices, index, group_styles=styles)["display_rows_checked"] == 4
    with pytest.raises(Exception, match="逐行断言失败"):
        _audit_quote_table(table, devices, index)


def test_synthetic_quote_data_does_not_implicitly_read_local_project_plan():
    rows, _ = quote_data([{"seq": 1, "name": "独立测试", "params": [{"n": 1, "text": "量程10mL", "star": False}]}],
                         {}, {}, {}, {"quote_placeholder": "____"})
    assert rows[0][4] == "1 量程10mL"

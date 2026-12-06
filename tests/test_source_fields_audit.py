"""Adversarial audits for source-field attribution and explicit config priority."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from entity_source_bridge import extract_profile, merge_profile
from prepare_generation_inputs import _brand_model
from repo_paths import load_project

PENDING = "【待确认】"


def corpus(text: str, filename: str = "设备资料.pdf", kind: str = "confirm") -> list[dict]:
    return [{"seq": 1, "file": filename, "source_file": "设备/" + filename,
             "source_sha256": "a" * 64, "kind": kind,
             "page_texts": [{"page": 1, "text": text, "source": "text_layer", "state": "text_layer",
                             "needs_review": False, "verification_status": "auto_passed"}]}]


def inventory(text: str) -> list[dict]:
    return [{"role": "bidder_attachment", "source_file": "投标主体/证据.pdf", "path": "/fixture/证据.pdf",
             "source_sha256": "a" * 64, "pages": [{"page": 1, "text": text, "source": "text_layer",
                "needs_review": False, "verification_status": "auto_passed"}]}]


class BrandModelSourceAuditTests(unittest.TestCase):
    def test_inline_accessory_model_is_not_the_primary_device_model(self):
        result = _brand_model(1, corpus("主设备说明书\n选配件及耗材\n支持厂商的RHT传感器(型号：S-100、S-200)\n", kind="brochure"))
        self.assertEqual(result["model"], PENDING)

    def test_verified_label_spelling_wins_over_a_normalized_filename(self):
        result = _brand_model(1, corpus("设备技术参数确认函\n型号：LRH-250F\n", "LRH250F-彩页.pdf"))
        self.assertEqual(result["model"], "LRH-250F")

    def test_decimal_model_versions_are_not_merged_as_the_same_model(self):
        records = corpus("型号：X1.2\n型号：X12\n")
        self.assertEqual(_brand_model(1, records)["model"], PENDING)

    def test_filename_alone_never_supplies_a_verified_model(self):
        self.assertEqual(_brand_model(1, corpus("设备说明书正文", "LRH250F-资料.pdf"))["model"], PENDING)

    def test_multiple_labelled_models_keep_the_field_pending(self):
        self.assertEqual(_brand_model(1, corpus("型号：X-100\n型号：Y-200\n"))["model"], PENDING)


class EntityAttributionAuditTests(unittest.TestCase):
    def test_another_company_performance_table_is_not_bound_to_current_bidder(self):
        text = ("单位名称：另一家公司\n1份类似业绩一览表\n合同金额\n发票金额\n开票时间\n"
                "1\n设备销售\n测试客户\n2026年1月\n100.00\n100.00\n2026-01-02\n")
        result = extract_profile(inventory(text), "当前投标人", Path("/fixture"))
        self.assertEqual(result["performances"], [])

    def test_repeated_name_labels_cannot_replace_legal_person_with_an_agent(self):
        text = ("法定代表人身份证明\n单位名称：当前投标人\n地址：测试地址\n"
                "姓名：法人甲\n性别：女\n职务：经理\n身份证号码：000000199001010000\n"
                "系\n当前投标人的法定代表人。\n委托代理人姓名：代理乙\n")
        result = extract_profile(inventory(text), "当前投标人", Path("/fixture"))
        name = result["entity_profile"].get("legal_representative", {}).get("name", {}).get("value")
        self.assertNotEqual(name, "代理乙")


class MergePriorityAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.package = self.root / "package"
        self.package.mkdir()
        self.evidence = self.package / "evidence.txt"
        self.evidence.write_text("测试来源原文", encoding="utf-8")
        self.source = {"file": "evidence.txt", "source_sha256": hashlib.sha256(self.evidence.read_bytes()).hexdigest(), "page": 1}
        self.value = lambda value: {"value": value, "sources": [deepcopy(self.source)],
                                    "verification_status": "auto_passed", "needs_review": False}
        self.profile = self.root / "work/entity_profile.json"
        self.profile.parent.mkdir()
        self.data = {"bidder_name": "当前投标人", "package_root": str(self.package),
                     "entity_profile": {"registered_address": self.value("来源地址")},
                     "performances": [{"client_name": self.value("来源客户")}]}
        self.profile.write_text(json.dumps(self.data), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_source_hash_is_revalidated_before_merging(self):
        self.evidence.write_text("来源已变化", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "来源"):
            merge_profile({"bidder_name": "当前投标人"}, self.profile, self.package)

    def test_explicit_field_value_wins_over_extracted_field(self):
        result = merge_profile({"bidder_name": "当前投标人", "entity_profile": {"registered_address": "显式地址"}}, self.profile, self.package)
        self.assertEqual(result["entity_profile"]["registered_address"], "显式地址")

    def test_explicit_empty_performance_list_is_not_repopulated_by_load_project(self):
        config = self.root / "config"
        config.mkdir()
        (config / "paths.json").write_text(json.dumps({"package_root": str(self.package)}), encoding="utf-8")
        (config / "project.json").write_text(json.dumps({"bidder_name": "当前投标人", "performances": []}), encoding="utf-8")
        with patch.dict("os.environ", {"BID_PROJECT_CONFIG": str(config / "project.json"),
                                        "BID_PATHS_CONFIG": str(config / "paths.json")}):
            result = load_project(self.root)
        self.assertEqual(result["performances"], [])


if __name__ == "__main__":
    unittest.main()

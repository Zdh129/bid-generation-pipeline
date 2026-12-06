"""Parameter-boundary regression tests; optional original-file audit is opt-in.

The V8 path is used only by tests as an evaluation reference. Generation imports
only parse_att3_params and never reads a reference answer through this module.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import parse_att3_params as parser

GROUP_PREFIXES = (
    "主要配置清单", "仪器最低配置", "仪器配置", "配置清单", "配制清单",
    "技术参数及性能", "技术参数", "测量范围", "精度", "分辨率", "配置",
)


def canonical(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def reference_body_forms(text: str) -> set[str]:
    """Ignore only reference clause numbers, stars and named group wrappers.

    A number is stripped at most once before and once after a group label. This
    must NOT turn "★1 7 英寸" into "英寸" and hide the missing quantitative 7.
    Every emitted form remains an exact body comparison, without fuzzy matching.
    """
    text = unicodedata.normalize("NFKC", text).strip().lstrip("★").lstrip()
    number = re.compile(r"^\d+(?:\.\d+)?(?:\s*[、.．]\s*|\s+)")
    bases = {text, number.sub("", text, count=1)}
    forms = set(bases)
    for base in bases:
        for label in GROUP_PREFIXES:
            if not base.startswith(label):
                continue
            body = base[len(label):].lstrip(" :：").lstrip("★").lstrip()
            forms.add(body)
            forms.add(number.sub("", body, count=1))
    return {canonical(body) for body in forms}


def quantity_tokens(text: str) -> list[str]:
    return re.findall(r"[≤≥≧≦±+\-]?\d+(?:\.\d+)*(?:[A-Za-zμµΩ%°]+(?:\d+[A-Za-zμµΩ%°]*)*)?", canonical(text))


def expand_display(tech: list[dict], split_plan: dict) -> list[dict]:
    result = []
    for record in tech:
        split = next((item for item in split_plan.get("splits", [])
                      if item["device_seq"] == record["device_seq"] and item["req_text"] == record["text"]), None)
        pieces = split["parts"] if split else [record["text"]]
        if "".join(pieces) != record["text"]:
            raise AssertionError("展示分段未完整覆盖语义条款")
        result.extend({**record, "text": piece} for piece in pieces)
    return result


class ParameterBoundaryTests(unittest.TestCase):
    def parse(self, *lines):
        return parser.drop_empty_parents(parser.parse_section_lines(list(lines)))

    def test_item_dot_followed_by_measurement_keeps_quantitative_digit(self):
        items = self.parse((5, "★1.7 英寸以上的触摸屏；"), (5, "2.接口：不少于6路。"))
        self.assertEqual(items[0]["n"], 1)
        self.assertEqual(items[0]["text"], "7 英寸以上的触摸屏；")
        self.assertTrue(items[0]["star"])
        self.assertEqual(items[0]["page"], 5)
        self.assertEqual(len(items), 2)

    def test_measurement_disambiguation_is_not_tied_to_a_device_or_value(self):
        items = self.parse((1, "1.用途：测试。"), (2, "★2.12 mm以上的间距。"), (2, "3.电源：220V。"))
        self.assertEqual(items[1]["n"], 2)
        self.assertEqual(items[1]["text"], "12 mm以上的间距。")
        self.assertTrue(items[1]["star"])
        self.assertEqual(items[1]["page"], 2)

    def test_real_subclauses_keep_their_full_number(self):
        items = self.parse((3, "12.主要配置清单："), (3, "12.1 全自动主机1套。"), (4, "12.7 搅拌器1套。"))
        self.assertEqual([x["n"] for x in items], ["12.1", "12.7"])
        self.assertEqual(items[1]["page"], 4)

    def test_wrapped_decimal_after_label_stays_a_value(self):
        items = self.parse((1, "1.湿度误差："), (2, "1.5 %RH"), (2, "2.电源：220V。"))
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["text"], "湿度误差：1.5 %RH")
        self.assertEqual(items[0]["page"], 1)

    def test_lone_decimal_quantity_without_list_context_keeps_both_digits(self):
        items = self.parse((1, "1.5 Hz"))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["text"], "1.5 Hz")

    def test_wrapped_fraction_keeps_number_comparison_and_unit(self):
        items = self.parse((1, "★1.误差：≤±"), (2, "0.15％，即最大误差±30μl。"), (2, "2.电源：220V。"))
        self.assertEqual(items[0]["text"], "误差：≤±0.15％，即最大误差±30μl。")
        self.assertTrue(items[0]["star"])
        self.assertEqual(len(items), 2)

    def test_fused_volume_and_group_heading_are_separated(self):
        items = self.parse((16, "6、内腔容积：不小于0.08m³配制清单"), (16, "1、主机1台"), (16, "2、载物托架不少于2块"))
        self.assertEqual([x["text"] for x in items], ["内腔容积：不小于0.08m³", "主机1台", "载物托架不少于2块"])
        self.assertEqual(items[0]["page"], 16)
        self.assertFalse(items[0]["star"])

    def test_group_boundary_works_for_other_units_and_labels(self):
        items = self.parse((1, "1.温度范围：20℃技术参数"), (2, "2.长度：20mm配置清单"), (2, "1.主机1台"))
        self.assertEqual(items[0]["text"], "温度范围：20℃")
        self.assertEqual(items[1]["text"], "长度：20mm")
        self.assertEqual(len(items), 3)

    def test_required_group_words_inside_body_are_not_deleted(self):
        items = self.parse((1, "1.交付时须提供配置清单"), (1, "2.资料中应包含技术参数"))
        self.assertEqual(items[0]["text"], "交付时须提供配置清单")
        self.assertEqual(items[1]["text"], "资料中应包含技术参数")

    def test_compound_sentence_is_not_split_to_inflate_semantic_count(self):
        items = self.parse((18, "2、电源要求：100-240V；环境温度：4-40℃；相对湿度："), (18, "5％-80％"))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["text"], "电源要求：100-240V；环境温度：4-40℃；相对湿度：5％-80％")

    def test_starred_parent_covers_its_unstarred_children(self):
        items = self.parse((18, "★7、精度："), (18, "7.1 电导率：±0.5%F.S"),
                           (19, "7.2 TDS：±0.5%F.S"), (19, "7.3 温度：±0.3℃"))
        self.assertEqual(len(items), 3)
        self.assertTrue(all(x["star"] for x in items))
        self.assertEqual([x["page"] for x in items], [18, 19, 19])

    def test_reference_normalization_cannot_hide_lost_quantitative_digit(self):
        forms = reference_body_forms("★1 7 英寸以上的触摸屏")
        self.assertIn(canonical("7 英寸以上的触摸屏"), forms)
        self.assertNotIn(canonical("英寸以上的触摸屏"), forms)
        self.assertIn(canonical("测量范围：0-500"), reference_body_forms("3 测量范围：0-500"))
        self.assertIn(canonical("5V 卤素灯1个"), reference_body_forms("配置2 5V 卤素灯1个"))

    def test_standalone_configuration_group_is_metadata_without_changing_text(self):
        items = self.parse((10, "配置清单："), (11, "1.主机1台。"), (11, "2.电源线1套。"))
        self.assertEqual([x["text"] for x in items], ["主机1台。", "电源线1套。"])
        one, two = (item["group_path"][0] for item in items)
        self.assertEqual(one["group_kind"], "configuration")
        self.assertEqual(one["label_raw"], "配置清单：")
        self.assertEqual(one["number_raw"], "")
        self.assertEqual(one["page"], 10)
        self.assertEqual(one["line_span"], [1, 1])
        self.assertEqual(items[0]["page"], 11)
        self.assertTrue(one["first_child"])
        self.assertFalse(two["first_child"])
        self.assertEqual(one["group_id"], two["group_id"])

    def test_numbered_parent_metadata_survives_title_removal(self):
        items = self.parse((3, "12.主要配置清单："), (3, "12.1 主机1套。"), (3, "12.2 试剂瓶1个。"))
        self.assertEqual(len(items), 2)
        group = items[0]["group_path"][0]
        self.assertEqual((group["number"], group["number_raw"], group["label_raw"]), ("12", "12.", "主要配置清单："))
        self.assertEqual(group["raw_text"], "12.主要配置清单：")
        self.assertTrue(group["first_child"])
        self.assertFalse(items[1]["group_path"][0]["first_child"])

    def test_parent_star_and_explicit_child_star_are_distinct(self):
        items = self.parse((18, "技术参数"), (19, "★7、精度："),
                           (19, "7.1 电导率：±0.5%F.S"), (19, "★7.2 TDS：±0.5%F.S"), (19, "7.3 温度：±0.3℃"))
        self.assertEqual(len(items), 3)
        self.assertTrue(all(item["star"] for item in items))
        self.assertEqual([item["child_explicit_star"] for item in items], [False, True, False])
        self.assertEqual([item["star_inherited"] for item in items], [True, False, True])
        path = items[0]["group_path"]
        self.assertEqual([g["group_kind"] for g in path], ["technical", "parameter_parent"])
        self.assertEqual((path[1]["label_raw"], path[1]["number_raw"], path[1]["star"]), ("精度：", "7、", True))

    def test_group_switch_does_not_leak_numbered_parent_to_configuration(self):
        items = self.parse((1, "技术参数"), (1, "★7、精度："), (1, "7.1 温度：±0.3℃"),
                           (2, "配置清单"), (2, "1.主机1台"), (2, "2.线缆1根"))
        self.assertEqual([g["label_raw"] for g in items[1]["group_path"]], ["配置清单"])
        self.assertFalse(items[1]["star"])
        self.assertFalse(items[1]["child_explicit_star"])
        self.assertTrue(items[1]["group_path"][0]["first_child"])

    def test_fused_group_preserves_raw_source_line_and_punctuation(self):
        items = self.parse((16, "技术参数"), (16, "6、内腔容积：不小于0.08m³配制清单："), (17, "1、主机1台"))
        self.assertEqual(items[0]["text"], "内腔容积：不小于0.08m³")
        group = items[1]["group_path"][0]
        self.assertEqual(group["label_raw"], "配制清单：")
        self.assertEqual(group["page"], 16)
        self.assertEqual(group["source_line_raw"], "6、内腔容积：不小于0.08m³配制清单：")
        self.assertEqual(items[1]["page"], 17)

    def test_generated_child_index_is_not_claimed_as_printed_number(self):
        items = self.parse((19, "★8、分辨率："), (19, "电导率：0.01-0.1；"), (19, "温度：0.1℃；"))
        self.assertEqual([item["n"] for item in items], ["8.1", "8.2"])
        self.assertEqual([item["child_explicit_number"] for item in items], [False, False])
        self.assertEqual([item["child_number_raw"] for item in items], ["", ""])

    def test_printed_child_number_retains_its_separator_and_not_the_star(self):
        items = self.parse((19, "★7、精度："), (19, "7.1 电导率：±0.5%F.S"), (19, "★7.2 TDS：±0.5%F.S"))
        self.assertEqual([item["child_explicit_number"] for item in items], [True, True])
        self.assertEqual([item["child_number_raw"] for item in items], ["7.1 ", "7.2 "])
        self.assertEqual([item["child_explicit_star"] for item in items], [False, True])


@unittest.skipUnless(os.environ.get("BID_FIDELITY_OFFICIAL_PDF"), "未显式配置官方附件，跳过真实材料审计")
class OriginalFileFidelityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path(os.environ["BID_FIDELITY_OFFICIAL_PDF"])
        cls.devices, cls.tech, cls.stars, _, cls.rows = parser.parse_att3(cls.source)

    def test_original_annex_counts_and_fix_evidence(self):
        self.assertEqual((len(self.devices), len(self.tech), len(self.stars)), (45, 461, 111))
        first = next(x for x in self.tech if x["device_seq"] == 7 and x["index"] == 1)
        self.assertTrue(first["text"].startswith("7 英寸"))
        self.assertEqual((first["page"], first["star"], first["param_n"]), (5, True, 1))
        volume = next(x for x in self.tech if x["device_seq"] == 34 and x["index"] == 6)
        self.assertEqual(volume["text"], "内腔容积：不小于0.08m³")
        self.assertEqual((volume["page"], volume["star"]), (16, False))

    def test_original_group_metadata_and_star_origin(self):
        first_child = next(x for x in self.tech if x["device_seq"] == 1 and x["param_n"] == "12.1")
        self.assertEqual(first_child["group_path"][-1]["raw_text"], "12.主要配置清单：")
        self.assertTrue(first_child["group_path"][-1]["first_child"])
        next_child = next(x for x in self.tech if x["device_seq"] == 1 and x["param_n"] == "12.2")
        self.assertFalse(next_child["group_path"][-1]["first_child"])
        inherited = [x for x in self.tech if x["device_seq"] == 43 and x["param_n"] in {"7.1", "7.2", "7.3", "8.1", "8.2", "8.3"}]
        self.assertEqual(len(inherited), 6)
        self.assertTrue(all(x["star"] and x["star_inherited"] and not x["child_explicit_star"] for x in inherited))
        cross_page = next(x for x in self.tech if x["device_seq"] == 18 and x["index"] == 17)
        self.assertEqual((cross_page["page"], cross_page["group_path"][0]["page"]), (11, 10))
        for record in self.tech:
            self.assertIn("group_path", record)
            self.assertIn("child_explicit_star", record)
            self.assertIn("child_explicit_number", record)
            self.assertIn("child_number_raw", record)

    @unittest.skipUnless(os.environ.get("BID_FIDELITY_SPLIT_PLAN"), "未配置展示分段计划")
    def test_existing_display_plan_remains_bound_to_same_original_text_and_hash(self):
        plan = json.loads(Path(os.environ["BID_FIDELITY_SPLIT_PLAN"]).read_text())
        sha = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.assertEqual(len(plan["splits"]), 3)
        for split in plan["splits"]:
            matched = [r for r in self.tech if r["device_seq"] == split["device_seq"] and r["text"] == split["req_text"]]
            self.assertEqual(len(matched), 1)
            self.assertEqual(matched[0]["page"], split["source_page"])
            self.assertEqual(split["source_sha256"], sha)
            self.assertEqual("".join(split["parts"]), split["req_text"])
        self.assertEqual(len(expand_display(self.tech, plan)), 464)

    @unittest.skipUnless(os.environ.get("BID_FIDELITY_V8_DOCX") and os.environ.get("BID_FIDELITY_SPLIT_PLAN"), "未配置只用于评估的V8和展示计划")
    def test_display_bodies_and_quantities_match_reference_without_importing_its_answers(self):
        from docx import Document
        plan = json.loads(Path(os.environ["BID_FIDELITY_SPLIT_PLAN"]).read_text())
        display = expand_display(self.tech, plan)
        reference = []
        current_seq = None
        for row in Document(os.environ["BID_FIDELITY_V8_DOCX"]).tables[0].rows[1:]:
            if "合计" in row.cells[0].text:
                continue
            if row.cells[0].text.strip().isdigit():
                current_seq = int(row.cells[0].text.strip())
            body = row.cells[4].text.strip()
            if body:
                reference.append((current_seq, body))
        self.assertEqual(len(display), len(reference))
        self.assertEqual(len(display), 464)
        for number, (actual, (seq, body)) in enumerate(zip(display, reference), 1):
            with self.subTest(display_row=number, device=seq):
                self.assertEqual(actual["device_seq"], seq)
                forms = reference_body_forms(body)
                self.assertIn(canonical(actual["text"]), forms)
                self.assertIn(quantity_tokens(actual["text"]), [quantity_tokens(form) for form in forms])


if __name__ == "__main__":
    unittest.main()

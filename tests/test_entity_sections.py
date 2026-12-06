from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from entity_sections import (PENDING, add_basic_sections, add_performance_section,
                             entity_content_status, identity_paragraphs, signature_paragraphs)


def add_table(doc, headers, rows):
    table = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    for row, values in zip(table.rows, [headers, *rows]):
        for cell, value in zip(row.cells, values):
            cell.text = str(value)
    return table


def add_body(doc, text):
    return doc.add_paragraph(text)


def all_text(doc):
    return "\n".join([p.text for p in doc.paragraphs]
                     + [c.text for table in doc.tables for row in table.rows for c in row.cells])


class EntitySectionsTests(unittest.TestCase):
    def test_blank_structure_is_generated_without_ocr_or_reference(self):
        doc = Document()
        status = add_basic_sections(doc, {"bidder_name": "测试甲公司"}, add_table, add_body)
        self.assertEqual(len(doc.tables), 2)
        self.assertEqual((len(doc.tables[0].rows), len(doc.tables[0].columns)), (13, 8))
        self.assertEqual((len(doc.tables[1].rows), len(doc.tables[1].columns)), (2, 2))
        self.assertIn("测试甲公司", doc.tables[0].cell(0, 1).text)
        self.assertIn("经营范围", doc.tables[1].cell(0, 0).text)
        self.assertEqual(doc.tables[0].cell(0, 1)._tc, doc.tables[0].cell(0, 7)._tc)
        self.assertEqual(doc.tables[0].cell(8, 2)._tc, doc.tables[0].cell(12, 2)._tc)
        self.assertEqual(len(doc.tables[0].cell(0, 1).paragraphs), 1)
        self.assertEqual(len(doc.tables[0].cell(7, 2).paragraphs), 1)
        self.assertEqual(len(doc.tables[0].cell(8, 2).paragraphs), 1)
        self.assertIsNone(doc.tables[0].rows[0].height)
        self.assertIn("entity_profile.business_scope", status["missing_fields"])
        self.assertFalse(status["reference_answer_used"])

    def test_two_projects_never_retain_company_person_or_performance_values(self):
        first = {"bidder_name": "甲方公司", "entity_profile": {
            "registered_address": "甲方地址", "legal_representative": {"name": "甲代表", "id_number": "SYNTHETIC-A"}},
            "performances": [{"project_name": "甲历史项目", "client_name": "甲客户"}]}
        second = {"bidder_name": "乙方公司"}
        one, two = Document(), Document()
        for doc, project in ((one, first), (two, second)):
            add_basic_sections(doc, project, add_table, add_body)
            add_performance_section(doc, project, add_table, add_body)
            for paragraph in identity_paragraphs(project, "2026-11-03"):
                add_body(doc, paragraph)
        self.assertIn("甲代表", all_text(one))
        for stale in ("甲方公司", "甲方地址", "甲代表", "SYNTHETIC-A", "甲历史项目", "甲客户"):
            self.assertNotIn(stale, all_text(two))
        self.assertIn("乙方公司", all_text(two))
        self.assertIn(PENDING, all_text(two))

    def test_identity_and_signatures_use_only_explicit_profile(self):
        project = {"bidder_name": "测试公司", "entity_profile": {"representative_mode": "authorized",
            "registered_address": "测试地址", "legal_representative": {"name": "法人甲", "gender": "女",
                "position": "经理", "id_number": "SYNTHETIC-ID"},
            "authorized_representative": {"name": "代理乙"}}}
        paragraphs = identity_paragraphs(project, {"cn": "2026年11月3日"})
        text = "\n".join(paragraphs)
        self.assertIn("姓名：法人甲", text)
        self.assertIn("委托代理人：代理乙（签字或盖章）", text)
        self.assertIn("投标人名称：测试公司（盖单位公章）", text)
        self.assertIn("日期：2026年11月3日", text)
        self.assertNotIn("法定代表人身份证明书", paragraphs)
        self.assertNotIn(PENDING, text)

    def test_authorized_mode_does_not_substitute_legal_representative(self):
        project = {"bidder_name": "测试公司", "entity_profile": {"representative_mode": "authorized",
                    "legal_representative": {"name": "法人甲"}}}
        signature = signature_paragraphs(project, "2026-11-03")
        self.assertIn("委托代理人：【待确认】", signature[1])
        self.assertNotIn("法人甲", signature[1])

    def test_unreviewed_structured_values_and_low_confidence_stay_pending(self):
        project = {"bidder_name": "测试公司", "entity_profile": {"registered_address": {
            "value": "未核实的地址", "verification_status": "unverified"}, "legal_representative": {
            "name": {"value": "低置信姓名", "verification_status": "human_verified", "confidence": 0.4}}}}
        doc = Document()
        add_basic_sections(doc, project, add_table, add_body)
        self.assertNotIn("未核实的地址", all_text(doc))
        self.assertNotIn("低置信姓名", all_text(doc))
        self.assertIn("entity_profile.legal_representative.name", entity_content_status(project)["missing_fields"])

    def test_zero_is_preserved_and_inputs_are_not_mutated(self):
        project = {"bidder_name": "测试公司", "entity_profile": {"employee_count": 0, "staff_counts": {"technicians": 0}}}
        before = deepcopy(project)
        doc = Document()
        add_basic_sections(doc, project, add_table, add_body)
        self.assertIn("员工总人数：0", all_text(doc))
        self.assertEqual(doc.tables[0].cell(12, 6).text.strip(), "0")
        self.assertEqual(project, before)

    def test_performance_columns_and_missing_values_are_explicit(self):
        doc = Document()
        missing = add_performance_section(doc, {}, add_table, add_body)
        self.assertEqual((len(doc.tables[0].rows), len(doc.tables[0].columns)), (6, 8))
        self.assertEqual(missing["missing_fields"], ["performances"])
        self.assertEqual(missing["configured_performances"], 0)
        self.assertEqual(doc.tables[0].cell(1, 1).text, PENDING)

    def test_multiple_invoices_keep_numbers_separate_and_total_is_reconciled(self):
        project = {"performances": [{"project_name": "已配项目", "invoices": [
            {"number": "SYNTHETIC-01", "amount": "10.10"}, {"number": "SYNTHETIC-02", "amount": "20.20"}],
            "contract_amount": 35, "contract_date": "2026-01-01", "client_name": "测试客户"}]}
        doc = Document()
        status = add_performance_section(doc, project, add_table, add_body)
        self.assertEqual(len(doc.tables[0].rows), 2)
        self.assertEqual(doc.tables[0].cell(1, 2).text, "SYNTHETIC-01\nSYNTHETIC-02")
        self.assertEqual(doc.tables[0].cell(1, 4).text, "30.30")
        self.assertEqual(status["missing_fields"], [])

    def test_metadata_has_field_names_and_no_personal_values(self):
        project = {"bidder_name": "测试公司", "entity_profile": {"legal_representative": {"name": "测试姓名"}}}
        result = entity_content_status(project)
        self.assertNotIn("测试姓名", json.dumps(result, ensure_ascii=False))
        self.assertFalse(result["reference_answer_used"])
        self.assertEqual(result["status"], "pending_review")
        self.assertFalse(result["ready_for_generation"])
        self.assertEqual(result["missing_count"], len(result["missing_fields"]))

    def test_invalid_date_and_conflicting_invoice_total_are_pending(self):
        self.assertIn("日期：【待确认】", signature_paragraphs({"bidder_name": "测试公司"}, "2026-02-30"))
        project = {"performances": [{"project_name": "已配项目", "invoices": [
            {"number": "SYNTHETIC-01", "amount": 10}], "invoice_total": 20,
            "contract_amount": 20, "contract_date": "2026-01-01", "client_name": "测试客户"}]}
        doc = Document()
        status = add_performance_section(doc, project, add_table, add_body)
        self.assertEqual(doc.tables[0].cell(1, 4).text, PENDING)
        self.assertIn("performances[0].invoice_total", status["missing_fields"])

    def test_explicit_human_confirmed_optional_blanks_are_not_missing(self):
        project = {"bidder_name": "测试公司", "entity_profile": {
            "fax": {"value": "", "verification_status": "human_verified", "confirmed_blank": True},
            "remarks": {"value": "", "verification_status": "human_verified", "confirmed_blank": True},
            "website": {"value": "", "verification_status": "human_verified", "approved_not_applicable": True}}}
        doc = Document()
        status = add_basic_sections(doc, project, add_table, add_body)
        self.assertEqual(doc.tables[0].cell(3, 1).text.strip(), "")
        self.assertEqual(doc.tables[0].cell(3, 5).text.strip(), "不适用")
        self.assertEqual(doc.tables[1].cell(1, 1).text.strip(), "")
        for field in ("fax", "website", "remarks"):
            self.assertNotIn("entity_profile." + field, status["missing_fields"])
            self.assertNotIn("entity_profile." + field, entity_content_status(project)["missing_fields"])

    def test_ordinary_blanks_unverified_blanks_and_required_identity_stay_pending(self):
        project = {"bidder_name": "测试公司", "entity_profile": {
            "fax": "", "remarks": {"value": "", "verification_status": "unverified", "confirmed_blank": True},
            "legal_representative": {"id_number": {"value": "", "verification_status": "human_verified", "confirmed_blank": True}}}}
        status = entity_content_status(project)
        for field in ("fax", "remarks", "legal_representative.id_number"):
            self.assertIn("entity_profile." + field, status["missing_fields"])

    def test_merged_cell_cleanup_preserves_real_multiline_content(self):
        project = {"bidder_name": "测试甲公司\n联合供货分支", "entity_profile": {
            "registered_address": "第一行地址\n第二行地址"}}
        doc = Document()
        add_basic_sections(doc, project, add_table, add_body)
        self.assertEqual(doc.tables[0].cell(0, 1).text, "测试甲公司\n联合供货分支")
        self.assertEqual(len(doc.tables[0].cell(0, 1).paragraphs), 1)
        self.assertEqual(doc.tables[0].cell(1, 1).text, "第一行地址\n第二行地址")


if __name__ == "__main__":
    unittest.main()

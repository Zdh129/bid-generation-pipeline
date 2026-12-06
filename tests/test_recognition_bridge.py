"""Offline boundary tests: provenance, rejected text and incomplete inputs."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
from recognition_bridge import RecognitionError, import_recognition, sha256_file
from prepare_generation_inputs import prepare


class RecognitionBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "a.pdf"
        self.source.write_bytes(b"source-version-1")
        self.inventory = [{"path": str(self.source), "source_file": "a.pdf", "page_count": 2}]

    def tearDown(self):
        self.temp.cleanup()

    def run_handoff(self, payload):
        path = self.root / "handoff.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return import_recognition(path, self.inventory)

    def minimal(self, pages=None):
        return {"documents": [{"source_file": "a.pdf", "source_sha256": sha256_file(self.source),
                               "pages": pages or [{"page": 1, "text": "evidence"}]}]}

    def test_minimal_import_preserves_provenance_without_promoting_unverified(self):
        result = self.run_handoff(self.minimal())
        pg = result["documents"][0]["pages"][0]
        self.assertEqual(pg["verification_status"], "unverified")
        self.assertTrue(pg["needs_review"])
        self.assertTrue(pg["source_hash_verified"])
        self.assertEqual(pg["source_sha256"], sha256_file(self.source))

    def test_hash_mismatch_and_unknown_file_are_rejected(self):
        manifest = self.minimal()
        manifest["documents"][0]["source_sha256"] = "0" * 64
        with self.assertRaisesRegex(RecognitionError, "不匹配"):
            self.run_handoff(manifest)
        manifest["documents"][0]["source_file"] = "unknown.pdf"
        with self.assertRaisesRegex(RecognitionError, "未知文件"):
            self.run_handoff(manifest)

    def test_basename_ambiguity_is_not_silently_resolved_by_hash(self):
        another = self.root / "nested" / "a.pdf"
        another.parent.mkdir()
        another.write_bytes(b"other")
        self.inventory.append({"path": str(another), "source_file": "nested/a.pdf", "page_count": 1})
        with self.assertRaisesRegex(RecognitionError, "同名歧义"):
            self.run_handoff(self.minimal())
        payload = self.minimal()
        payload["documents"][0]["source_file"] = "nested/a.pdf"
        payload["documents"][0]["source_sha256"] = sha256_file(another)
        self.assertEqual(self.run_handoff(payload)["counts"]["pages"], 1)

    def test_illegal_duplicate_and_out_of_range_pages(self):
        for number in (0, -1, True, "1", 3):
            with self.subTest(number=number), self.assertRaises(RecognitionError):
                self.run_handoff(self.minimal([{"page": number, "text": "x"}]))
        with self.assertRaisesRegex(RecognitionError, "重复"):
            self.run_handoff(self.minimal([{"page": 1, "text": "x"}, {"page": 1, "text": "y"}]))

    def test_rejected_blocks_and_rejected_cell_cannot_leak_summary_text(self):
        payload = self.minimal([{"page": 1, "text": "REJECTED summary", "blocks": [
            {"id": "bad", "text": "REJECTED", "verification_status": "rejected"},
            {"id": "table", "text": "REJECTED table summary", "verification_status": "human_verified",
             "table": {"cells": [{"row": 0, "col": 0, "text": "accepted"},
                                   {"row": 0, "col": 1, "text": "REJECTED", "verification_status": "rejected"}]}}
        ]}])
        page = self.run_handoff(payload)["documents"][0]["pages"][0]
        self.assertEqual(page["text"], "accepted")
        self.assertEqual(page["blocks"][0]["text"], "accepted")
        self.assertEqual(page["rejected_blocks"], 1)
        self.assertFalse(page["needs_review"])

    def test_low_confidence_cannot_become_confirmed_by_label(self):
        payload = self.minimal([{"page": 1, "text": "candidate", "confidence": 0.2,
                                 "verification_status": "human_verified"}])
        page = self.run_handoff(payload)["documents"][0]["pages"][0]
        self.assertEqual(page["verification_status"], "human_verified")
        self.assertTrue(page["needs_review"])
        self.assertEqual(page["confidence"], 0.2)

    def test_existing_intermediate_single_document_and_reading_order(self):
        payload = {"document": {"source_file": "a.pdf", "source_hash_sha256": sha256_file(self.source),
                                 "page_count": 1}, "pages": [{"page_number": 2}], "blocks": [
            {"id": "later", "page": 2, "reading_order": 2, "text": "second", "bbox": [1, 2, 3, 4],
             "confidence": 0.9, "verification_status": "human_verified"},
            {"id": "first", "page": 2, "reading_order": 1, "text": "first", "verification_status": "human_verified"}]}
        page = self.run_handoff(payload)["documents"][0]["pages"][0]
        self.assertEqual(page["text"], "first\nsecond")
        self.assertEqual(page["blocks"][1]["bbox"], [1, 2, 3, 4])
        self.assertFalse(page["needs_review"])

    def test_missing_hash_keeps_review_and_repeated_documents_fail(self):
        payload = self.minimal()
        del payload["documents"][0]["source_sha256"]
        page = self.run_handoff(payload)["documents"][0]["pages"][0]
        self.assertFalse(page["source_hash_verified"])
        self.assertTrue(page["needs_review"])
        payload["documents"].append(payload["documents"][0].copy())
        with self.assertRaisesRegex(RecognitionError, "重复交接"):
            self.run_handoff(payload)

    def test_manifest_schema_accepts_both_contracts(self):
        import jsonschema
        schema = json.loads((TOOLS.parent / "schema/recognition-handoff.schema.json").read_text())
        jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.validate(self.minimal(), schema)
        jsonschema.validate({"document": {"source_file": "a.pdf"}, "pages": [{"page_number": 1}], "blocks": []}, schema)


class PrepareInputsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "source"
        self.tender = self.root / "1. 官方招标文件"
        self.attachments = self.root / "3.生成初稿标书/生成初版标书所需资料"
        self.device = self.attachments / "3、投标设备信息（JS）/包2-01#设备"
        self.device.mkdir(parents=True)
        self.tender.mkdir()
        self.annex = self.tender / "附件3采购参数.pdf"
        import pymupdf
        with pymupdf.open() as doc:
            pg = doc.new_page()
            pg.insert_text((40, 50), "（一）自动电位滴定仪\n1. 量程：0-100ml，仪器用于实验室常规检测并提供操作说明和维护说明。\n★2. 重复性：≤0.2%", fontname="china-s", fontsize=12)
            doc.save(self.annex)
        self.confirm = self.device / "设备参数确认函.pdf"
        with pymupdf.open() as doc:
            doc.new_page()
            doc.save(self.confirm)
        self.reference = self.root / "某项目_V8_旧稿.docx"
        self.reference.write_bytes(b"not a valid DOCX; must never be read")
        self.paths = {"package_root": str(self.root), "tender_dir": str(self.tender),
                      "attachments_dir": str(self.attachments), "v8": str(self.reference)}
        self.work = Path(self.temp.name) / "work"

    def tearDown(self):
        self.temp.cleanup()

    def test_prepare_original_files_has_explicit_pending_and_no_reference_answer(self):
        with patch("subprocess.run", side_effect=AssertionError("No subprocess/OCR is allowed")):
            result = prepare(self.paths, {}, self.work)
        status = result["recognition_status"]
        self.assertFalse(status["recognition_run"])
        self.assertFalse(status["ready_for_generation"])
        self.assertEqual(status["pending_pages"], 1)
        self.assertFalse(status["reference_answer_used"])
        self.assertEqual(result["counts"]["devices"], 1)
        self.assertEqual(result["counts"]["tech_params"], 2)
        for name in ("devices.json", "requirements.json", "att_corpus/index.json", "r9/attachments_inventory.json",
                     "r9/brand_model_r9.json", "recognition_status.json"):
            self.assertTrue((self.work / name).is_file(), name)
        brand = json.loads((self.work / "r9/brand_model_r9.json").read_text())["1"]
        self.assertEqual(brand["brand"], "【待确认】")
        self.assertEqual(brand["model"], "【待确认】")

    def test_imported_device_text_is_candidate_only_and_review_survives(self):
        handoff = Path(self.temp.name) / "handoff.json"
        handoff.write_text(json.dumps({"documents": [{"source_file": self.confirm.relative_to(self.root).as_posix(),
            "source_sha256": sha256_file(self.confirm), "pages": [{"page": 1, "text": "品牌：Acme\n型号：X-123", "confidence": 0.7}]}]}))
        result = prepare(self.paths, {}, self.work, handoff)
        self.assertEqual(result["recognition_status"]["pending_pages"], 0)
        self.assertEqual(result["recognition_status"]["needs_review_pages"], 1)
        brand = json.loads((self.work / "r9/brand_model_r9.json").read_text())["1"]
        self.assertEqual(brand["model"], "【待确认】")
        self.assertEqual(brand["model_candidates"][0]["value"], "X-123")
        self.assertEqual(brand["model_candidates"][0]["sources"][0]["page"], 1)
        self.assertTrue(brand["model_candidates"][0]["sources"][0]["needs_review"])

    def test_invalid_handoff_does_not_write_generation_inputs(self):
        handoff = Path(self.temp.name) / "handoff.json"
        handoff.write_text(json.dumps({"source_file": "missing.pdf", "pages": [{"page": 1, "text": "bad"}]}))
        with self.assertRaises(RecognitionError):
            prepare(self.paths, {}, self.work, handoff)
        self.assertFalse(self.work.exists())

    def test_repeat_prepare_replaces_old_corpus_and_invalid_import_preserves_old(self):
        prepare(self.paths, {}, self.work)
        stale = self.work / "att_corpus/eq99_stale_from_old_run.json"
        stale.write_text('{"text":"old evidence"}')
        prepare(self.paths, {}, self.work)
        self.assertFalse(stale.exists())
        before = (self.work / "devices.json").read_bytes()
        invalid = Path(self.temp.name) / "bad-handoff.json"
        invalid.write_text('{"source_file":"unknown.pdf","pages":[{"page":1,"text":"bad"}]}')
        with self.assertRaises(RecognitionError):
            prepare(self.paths, {}, self.work, invalid)
        self.assertEqual((self.work / "devices.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

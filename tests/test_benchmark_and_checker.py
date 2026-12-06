"""Regressions for positive-control comparison and trustworthy check reports."""
from __future__ import annotations

import copy
from contextlib import redirect_stdout
import io
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_layout
from generate_docx import render_document, set_style_font
from pdf_safe import SafePage
import v8_benchmark


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.image = self.root / "figure.png"
        Image.new("RGB", (80, 50), "red").save(self.image)
        self.reference = self.root / "reference.docx"
        doc = Document()
        doc.add_heading("1、投标函", 1)
        doc.add_paragraph("项目名称：仪器采购")
        doc.add_paragraph("质保期：验收合格之日起2年。")
        doc.add_paragraph("收到报修2小时响应，24小时提出意见，48小时到场。")
        doc.add_paragraph("测试秘密正文 不应落入基准文件")
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "设备"
        table.cell(0, 1).text = "金额"
        table.cell(1, 0).text = "仪器甲"
        table.cell(1, 1).text = "180"
        doc.add_picture(str(self.image))
        doc.add_paragraph("图 1 证明材料", "Caption")
        doc.save(self.reference)

    def tearDown(self):
        self.temp.cleanup()

    def test_reference_is_full_score_and_self_comparison_is_exact(self):
        benchmark = v8_benchmark.extract_benchmark(self.reference)
        report = v8_benchmark.compare_docx(benchmark, self.reference)
        self.assertTrue(benchmark["reference_is_full_score"])
        self.assertTrue(report["summary"]["matches_reference"])
        self.assertEqual(report["differences"], [])
        self.assertEqual(benchmark["counts"]["image_references"], 1)
        self.assertEqual(benchmark["counts"]["physical_cells"], 4)
        self.assertNotIn("测试秘密正文", json.dumps(benchmark, ensure_ascii=False))
        self.assertNotIn("仪器甲", json.dumps(benchmark, ensure_ascii=False))

    def test_changed_commitment_cell_and_missing_image_are_located(self):
        benchmark = v8_benchmark.extract_benchmark(self.reference)
        candidate = self.root / "candidate.docx"
        doc = Document(self.reference)
        doc.paragraphs[2].text = "质保期：验收合格之日起1年。"
        doc.tables[0].cell(1, 1).text = "160"
        drawing = doc.element.body.xpath(".//w:drawing")[0]
        drawing.getparent().remove(drawing)
        doc.save(candidate)
        report = v8_benchmark.compare_docx(benchmark, candidate)
        self.assertFalse(report["summary"]["matches_reference"])
        self.assertIn("fields", report["summary"]["by_category"])
        self.assertIn("commitments", report["summary"]["by_category"])
        self.assertIn("images", report["summary"]["by_category"])
        self.assertTrue(any(d["location"] == "table[0].row[1].cell[1]" for d in report["differences"]))

    def test_repeated_image_relationships_preserve_document_order(self):
        other = self.root / "other.png"
        Image.new("RGB", (80, 50), "blue").save(other)
        doc = Document()
        for picture in (self.image, other, self.image):
            doc.add_picture(str(picture))
        path = self.root / "repeated.docx"
        doc.save(path)
        images = v8_benchmark.extract_benchmark(path)["images"]
        self.assertEqual(len(images), 3)
        self.assertEqual(images[0]["asset_sha256"], images[2]["asset_sha256"])
        self.assertNotEqual(images[0]["asset_sha256"], images[1]["asset_sha256"])

    def test_comparison_report_limits_details_without_hiding_difference_count(self):
        benchmark = v8_benchmark.extract_benchmark(self.reference)
        doc = Document()
        doc.add_paragraph("替换后的不同内容")
        candidate = self.root / "different.docx"
        doc.save(candidate)
        report = v8_benchmark.compare_docx(benchmark, candidate, max_differences=2)
        self.assertEqual(len(report["differences"]), 2)
        self.assertTrue(report["summary"]["truncated"])
        self.assertGreater(report["summary"]["difference_groups"], 2)

    def test_chinese_numbered_fields_compare_values_separately_from_signature_slots(self):
        reference, candidate = self.root / "field_reference.docx", self.root / "field_candidate.docx"
        doc = Document()
        for text in ("投 标 人：甲(集团)有限公司（加盖公章）", "3.交货期：60日历日。", "5.质保期：2年。",
                     "日期：2026年11月3日", "日期：2026年11月3日"):
            doc.add_paragraph(text)
        doc.save(reference)
        doc = Document()
        for text in ("增加的结构段落", "投标人：甲(集团)有限公司", "六 、 交 货 期 ： 60 日历日",
                     "（七）质 保 期：2 年", "日期：2026年11月3日"):
            doc.add_paragraph(text)
        doc.save(candidate)
        benchmark = v8_benchmark.extract_benchmark(reference)
        report = v8_benchmark.compare_docx(benchmark, candidate)
        self.assertTrue(report["summary"]["semantic_fields_match"])
        self.assertEqual(report["summary"]["semantic_fields_checked"], 4)
        self.assertFalse(report["summary"]["strict_field_structure_match"])
        self.assertIn("field_occurrences", report["summary"]["by_category"])
        self.assertNotIn("fields", report["summary"]["by_category"])
        self.assertEqual(report["field_comparison"]["bid_date"]["expected_occurrences"], 2)
        self.assertEqual(report["field_comparison"]["bid_date"]["actual_occurrences"], 1)
        self.assertEqual(report["field_comparison"]["bidder_name"]["actual_values"], ["甲(集团)有限公司"])
        doc.paragraphs[3].text = "七、质保期：1年"
        doc.save(candidate)
        changed = v8_benchmark.compare_docx(benchmark, candidate)
        self.assertFalse(changed["summary"]["semantic_fields_match"])
        self.assertFalse(changed["field_comparison"]["warranty"]["semantic_match"])

    def test_field_normalization_preserves_decimal_values(self):
        self.assertNotEqual(v8_benchmark.normalize_field_value("2.0年。"), v8_benchmark.normalize_field_value("20年"))

    def test_cli_distinguishes_match_difference_and_evaluation_error(self):
        benchmark = self.root / "benchmark.json"
        report = self.root / "report.json"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(v8_benchmark.main(["extract", "--docx", str(self.reference), "-o", str(benchmark)]), 0)
            self.assertEqual(v8_benchmark.main(["compare", "--benchmark", str(benchmark), "--docx", str(self.reference), "-o", str(report)]), 0)
            doc = Document(self.reference)
            doc.add_paragraph("新增条目")
            different = self.root / "different.docx"
            doc.save(different)
            self.assertEqual(v8_benchmark.main(["compare", "--benchmark", str(benchmark), "--docx", str(different), "-o", str(report)]), 1)
            self.assertEqual(v8_benchmark.main(["compare", "--benchmark", str(benchmark), "--docx", str(self.root / "missing.docx"), "-o", str(report)]), 2)
        self.assertIn("evaluation_error", json.loads(report.read_text()))


class CheckReportTests(unittest.TestCase):
    def test_not_applicable_and_engine_errors_are_never_counted_as_pass_or_failure(self):
        ids = ("pass", "na", "fail", "error", "unimplemented")
        catalog = {"checks": [{"id": cid, "name": cid, "severity": "阻断"} for cid in ids]}
        def broken(_):
            raise AttributeError("test engine failure")
        handlers = {
            "pass": lambda _: check_layout.result("pass", True, "通过"),
            "na": lambda _: check_layout.result("na", True, "不适用", not_applicable=True),
            "fail": lambda _: check_layout.result("fail", False, "真实版式问题"),
            "error": broken,
        }
        with mock.patch.object(check_layout, "load_checks", return_value=catalog), \
             mock.patch.object(check_layout, "HANDLERS", handlers), \
             mock.patch.object(check_layout, "Context", return_value=mock.Mock()), \
             mock.patch.object(Path, "is_file", return_value=True):
            report = check_layout.run_checks(docx_path="fixture.docx")
        summary = report["summary"]
        self.assertEqual([summary[k] for k in ("passed", "failed", "not_applicable", "errors", "skipped")], [1, 1, 1, 1, 1])
        self.assertEqual(summary["total"], 5)
        self.assertEqual(summary["failed_ids"], ["fail"])
        self.assertEqual(summary["error_ids"], ["error"])
        self.assertFalse(summary["complete"])
        for result in report["results"]:
            if result["status"] in {"not_applicable", "error", "skipped"}:
                self.assertIsNone(result["passed"])
        with mock.patch.object(check_layout, "run_checks", return_value=report), redirect_stdout(io.StringIO()):
            self.assertEqual(check_layout.main(["--docx", "fixture.docx"]), 2)

    def test_missing_input_is_evaluation_error_not_fifty_seven_layout_failures(self):
        report = check_layout.run_checks(docx_path="/definitely-missing-check-input.docx")
        self.assertEqual(report["summary"]["failed"], 0)
        self.assertEqual(report["summary"]["run_errors"], 1)
        self.assertEqual(report["results"], [])


class CaptionTests(unittest.TestCase):
    def test_only_same_adjacent_image_caption_is_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            Image.new("RGB", (100, 80), "white").save(root / "one.png")
            Image.new("RGB", (100, 80), "blue").save(root / "two.png")
            def image(block_id, order, asset):
                return {"id": block_id, "type": "image", "page": 1, "reading_order": order,
                        "bbox": [0, 0, 100, 80], "image": {"asset_id": asset, "caption": "图 1 材料"}}
            data = {"pages": [], "assets": [{"id": "one", "path": "one.png", "type": "image"},
                                               {"id": "two", "path": "two.png", "type": "image"}],
                    "blocks": [image("i1", 0, "one"),
                               {"id": "cap1", "type": "figure_caption", "page": 1, "reading_order": 1, "text": "图１　材料"},
                               image("i2", 2, "two"),
                               {"id": "different", "type": "figure_caption", "page": 1, "reading_order": 3, "text": "图 2 不同材料"}]}
            doc = render_document(data, root, {"auto_toc": False})
            text = [p.text for p in doc.paragraphs]
            self.assertEqual(text.count("图 1 材料"), 2)  # two separate figures retain their own caption
            self.assertNotIn("图１　材料", text)
            self.assertIn("图 2 不同材料", text)
            self.assertEqual(len(doc.inline_shapes), 2)


class HeadingStyleTests(unittest.TestCase):
    def test_explicit_black_removes_office_heading_theme_color(self):
        doc = Document()
        style = doc.styles["Heading 1"]
        rpr = style.element.get_or_add_rPr()
        color = rpr.find(qn("w:color"))
        if color is None:
            color = OxmlElement("w:color")
            rpr.append(color)
        for key, value in (("val", "4472C4"), ("themeColor", "accent1"), ("themeTint", "20"), ("themeShade", "80")):
            color.set(qn("w:" + key), value)
        set_style_font(style, "黑体", "Times New Roman", 14, True)
        self.assertEqual(dict(color.attrib), {qn("w:val"): "000000"})

    def test_generated_heading_styles_are_black_including_deeper_levels(self):
        data = {"blocks": [{"id": "heading", "type": "heading", "page": 1,
                             "reading_order": 1, "level": 1, "text": "1、投标函"}]}
        doc = render_document(data, Path("."), {"auto_toc": False})
        for level in range(1, 7):
            color = doc.styles[f"Heading {level}"].element.get_or_add_rPr().find(qn("w:color"))
            self.assertIsNotNone(color)
            self.assertEqual(dict(color.attrib), {qn("w:val"): "000000"})


class PdfSearchTests(unittest.TestCase):
    def test_search_hits_have_actual_geometry_and_whitespace_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.pdf"
            out = canvas.Canvas(str(path), pagesize=(300, 400))
            out.drawString(20, 350, "Alpha Beta")
            out.drawString(20, 200, "Alpha Beta")
            out.save()
            doc = mock.Mock(path=path, _sizes=[(300, 400)], _texts=["Alpha Beta\nAlpha Beta"])
            page = SafePage(doc, 0)
            hits = page.search_for("Alpha Beta")
            self.assertEqual(len(hits), 2)
            self.assertTrue(all(hit.x1 > hit.x0 and hit.y1 > hit.y0 for hit in hits))
            self.assertLess(hits[0].y0, hits[1].y0)
            self.assertGreater(hits[0].y0, 0)
            self.assertEqual(len(page.search_for("AlphaBeta")), 2)
            self.assertEqual(page.search_for("Missing"), [])


class ReadinessBoundaryTests(unittest.TestCase):
    """A status boolean must not certify incomplete or stale generation inputs."""
    def setUp(self):
        import run_generation
        import entity_sections
        self.entry = run_generation
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.work = self.root / "work"
        (self.work / "r9").mkdir(parents=True)
        self.package = self.root / "package"
        self.source = self.package / "attachments" / "confirmation.pdf"
        self.source.parent.mkdir(parents=True)
        import pymupdf
        raw="型号：ABC-1\n1、容量：10mL\n2、其他参数：明确"
        with pymupdf.open() as pdf:
            page=pdf.new_page();page.insert_text((40,40),raw,fontname='china-s',fontsize=10);pdf.save(self.source)
        self.paths = {"package_root": str(self.package)}
        self.project = {"evidence_selection": {"selections": []}}
        self.param = {"id": "P01-1", "device_seq": 1, "device": "仪器", "param_n": 1,
                      "index": 1, "text": "容量：≥10mL", "star": False}
        self.requirements = {"tech_params": [self.param], "devices": [{"seq":1,"name":"仪器","n_params":1,"n_star":0}], "business_requirements_status": "verified",
                             "counts": {"devices": 1, "tech_params": 1, "star_params": 0}}
        # Readiness exercises a real local machine result, not an ungrounded
        # handwritten positive that could bypass the freeze trust boundary.
        self.write("att_corpus/eq01_confirm.json",{'seq':1,'file':self.source.name,
            'path':str(self.source),'source_file':'attachments/confirmation.pdf',
            'source_sha256':hashlib.sha256(self.source.read_bytes()).hexdigest(),'kind':'confirm',
            'page_texts':[{'page':1,'text':raw,'source':'recognition_import',
                'verification_status':'auto_passed','needs_review':False}]})
        from judge_deviations import judge_one,load_corpus
        self.judgement=judge_one(self.param,load_corpus(self.work/'att_corpus')[1],[])
        self.write("devices.json", [{"seq": 1, "name": "仪器", "n_params": 1,
                                     "params": [{"n": 1, "index": 1, "text": self.param["text"], "star": False}]}])
        self.write("requirements.json", self.requirements)
        self.write("deviation_judgements.json", {"n_params": 1, "judgements": [self.judgement]})
        self.write("r9/brand_model_r9.json", {"1": {"seq": 1, "brand": "制造商", "model": "ABC-1"}})
        self.write("recognition_status.json", {
            "ready_for_generation": True, "pending_pages": 0, "needs_review_pages": 0,
            "counts": {"documents": 1, "devices": 1, "tech_params": 1, "pending_pages": 0, "needs_review_pages": 0, "extract_errors": 0},
            "documents": [{"source_file": "attachments/confirmation.pdf", "path": str(self.source),
                           "source_sha256": hashlib.sha256(self.source.read_bytes()).hexdigest(),
                           "pages": [{"page": 1, "state": "text_layer", "verification_status": "auto_passed", "needs_review": False}]}]})
        (self.work / "ceiling_prices.csv").write_text("限价\n序号,名称,参数,单位,数量,单价,合价\n1,仪器,,台,1,10,10\n", encoding="utf-8")
        self.root_patch = mock.patch.object(self.entry, "ROOT", self.root)
        self.paths_patch = mock.patch.object(self.entry, "load_paths", return_value=self.paths)
        self.project_patch = mock.patch.object(self.entry, "load_project", return_value=self.project)
        # Entity field completeness has its own module tests. These readiness
        # tests isolate the caller's other boundaries behind a confirmed result.
        self.real_entity_status = entity_sections.entity_content_status
        self.entity_patch = mock.patch.object(entity_sections, "entity_content_status",
                                             return_value={"ready_for_generation": True, "missing_count": 0,
                                                           "status": "fixture_confirmed"})
        self.root_patch.start()
        self.paths_patch.start()
        self.project_patch.start()
        self.entity_patch.start()

    def tearDown(self):
        self.entity_patch.stop()
        self.project_patch.stop()
        self.paths_patch.stop()
        self.root_patch.stop()
        self.temp.cleanup()

    def write(self, relative, value):
        path = self.work / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def checked_readiness(self):
        # These cases test source/business gates against current derived data.
        # Model freshness has separate architecture integration counterexamples.
        try:
            self.entry.materialize_model()
        except (ValueError, FileNotFoundError):
            pass
        return self.entry.readiness()

    def test_complete_fixture_is_ready(self):
        report = self.checked_readiness()
        self.assertTrue(report["ready"], report["errors"])

    def test_missing_duplicate_and_illegal_judgements_cannot_unlock_generation(self):
        mutations = {
            "empty": [],
            "duplicate": [self.judgement, self.judgement],
            "illegal_verdict": [{**self.judgement, "verdict": "错误的未知结论"}],
            "missing_verdict": [{k: v for k, v in self.judgement.items() if k != "verdict"}],
            "wrong_text": [{**self.judgement, "req_text": "容量：≥1000mL"}],
            "wrong_id": [{**self.judgement, "id": "P02-1"}],
        }
        for name, rows in mutations.items():
            with self.subTest(name=name):
                self.write("deviation_judgements.json", {"n_params": len(rows), "judgements": rows})
                self.assertFalse(self.checked_readiness()["ready"])

    def test_pending_business_and_brand_are_explicit_gates(self):
        self.write("requirements.json", {**self.requirements, "business_requirements_status": "pending_review"})
        self.assertFalse(self.checked_readiness()["ready"])
        self.write("requirements.json", self.requirements)
        self.write("r9/brand_model_r9.json", {"1": {"brand": "【待确认】", "model": "ABC-1"}})
        self.assertFalse(self.checked_readiness()["ready"])

    def test_brand_model_must_cover_every_current_device(self):
        self.write("r9/brand_model_r9.json", {})
        self.assertFalse(self.checked_readiness()["ready"])

    def test_ready_boolean_without_source_document_inventory_is_insufficient(self):
        status = json.loads((self.work / "recognition_status.json").read_text())
        status["documents"] = []
        self.write("recognition_status.json", status)
        self.assertFalse(self.checked_readiness()["ready"])

    def test_extracted_bid_date_must_be_real_calendar_date(self):
        import bid_r3_fixes
        text = self.root / "invalid_date.txt"
        text.write_text("投标文件递交的截止时间\n包2：2026年2月31日", encoding="utf-8")
        with mock.patch.object(bid_r3_fixes, "load_project", return_value={"package_no": "2"}):
            with self.assertRaises(ValueError):
                bid_r3_fixes.resolve_bid_date(text)

    def test_missing_or_unconfirmed_attachment_selection_blocks_formal_readiness(self):
        self.project.pop("evidence_selection")
        self.assertFalse(self.checked_readiness()["ready"])
        self.project["evidence_selection"] = {"selections": [{"status": "pending_selection"}]}
        self.assertFalse(self.checked_readiness()["ready"])
        self.project["evidence_selection"] = {"selections": []}  # this fixture has no brochure
        self.assertTrue(self.checked_readiness()["ready"])

    def test_pending_actual_attachment_selection_cannot_publish_formal_output(self):
        self.entry.materialize_model()
        output = self.root / "formal_output"
        def built(*args, **kwargs):
            stage = Path(kwargs["env"]["BID_OUT_DIR"])
            Document().save(stage / "bid_from_template.docx")
            (stage / "build_meta.json").write_text('{"status":"built"}', encoding="utf-8")
            (stage / "evidence_selection.json").write_text('{"status":"pending_selection"}', encoding="utf-8")
            return mock.Mock(returncode=0, stdout="fixture build finished")
        with mock.patch.object(self.entry, "check_configuration", return_value=({}, {})), \
             mock.patch.object(self.entry, "readiness", return_value={"ready": True, "errors": []}), \
             mock.patch.object(self.entry, "runtime_environment", return_value=({}, Path("/unneeded"))), \
             mock.patch.object(self.entry.subprocess, "run", side_effect=built):
            with self.assertRaisesRegex(RuntimeError, "附件选择"):
                self.entry.build(output, docx_only=True)
        self.assertFalse(output.exists())
        self.assertFalse(list(self.root.glob(".generation-stage-*")))

    def test_real_missing_entity_fields_block_formal_build_before_subprocess(self):
        import entity_sections
        output = self.root / "must_not_publish"
        with mock.patch.object(entity_sections, "entity_content_status", side_effect=self.real_entity_status), \
             mock.patch.object(self.entry, "check_configuration", return_value=({}, {})), \
             mock.patch.object(self.entry.subprocess, "run") as process:
            report = self.checked_readiness()
            self.assertFalse(report["ready"])
            self.assertFalse(report["entity_content"]["ready_for_generation"])
            self.assertGreater(report["entity_content"]["missing_count"], 0)
            self.assertTrue(any("主体" in error for error in report["errors"]))
            with self.assertRaisesRegex(ValueError, "正式成品尚未就绪"):
                self.entry.build(output, docx_only=True)
            process.assert_not_called()
        self.assertFalse(output.exists())
        self.assertFalse(list(self.root.glob(".generation-stage-*")))

    def test_changed_source_bytes_invalidate_prior_recognition_status(self):
        self.assertTrue(self.checked_readiness()["ready"])
        self.source.write_bytes(b"a different evidence version")
        self.assertFalse(self.checked_readiness()["ready"])

    def test_recognition_path_cannot_escape_package_root(self):
        status_path = self.work / "recognition_status.json"
        status = json.loads(status_path.read_text())
        outside = self.root / "outside.pdf"
        outside.write_bytes(b"outside package")
        status["documents"][0].update(source_file="../outside.pdf", path=str(outside),
                                      source_sha256=hashlib.sha256(outside.read_bytes()).hexdigest())
        self.write("recognition_status.json", status)
        self.assertFalse(self.checked_readiness()["ready"])

    def test_prepare_postvalidation_failure_preserves_all_existing_work(self):
        from types import SimpleNamespace
        import prepare_generation_inputs
        import ceiling_prepare
        import bid_r3_fixes
        import pymupdf
        tender = self.root / "tender"
        tender.mkdir()
        (tender / "main.pdf").write_bytes(b"local fixture; pdf reader is stubbed")
        self.write("preparation_report.json", {"status": "prepared", "run": "previous"})
        snapshot = {str(p.relative_to(self.work)): p.read_bytes() for p in self.work.rglob("*") if p.is_file()}

        def ceiling(paths, project, destination, soffice):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text("new ceiling", encoding="utf-8")
            return {"items": [{"seq": 1, "name": "仪器"}]}

        def inputs(paths, project, work, recognition):
            work.mkdir(parents=True, exist_ok=True)
            (work / "devices.json").write_text(json.dumps([{"seq": 2, "name": "另一仪器"}]), encoding="utf-8")
            (work / "requirements.json").write_text('{"changed":true}', encoding="utf-8")
            return {"fixture": "new inputs"}

        class Pdf:
            def __iter__(self):
                return iter([SimpleNamespace(get_text=lambda _: "投标文件递交的截止时间\n包2：2026年11月3日")])
            def close(self):
                pass

        with mock.patch.object(self.entry, "check_configuration", return_value=({"tender_dir": str(tender)}, {})), \
             mock.patch.object(self.entry, "runtime_environment", return_value=({}, Path("/unneeded"))), \
             mock.patch.object(ceiling_prepare, "prepare_ceiling", side_effect=ceiling), \
             mock.patch.object(prepare_generation_inputs, "prepare", side_effect=inputs), \
             mock.patch.object(pymupdf, "open", return_value=Pdf()), \
             mock.patch.object(bid_r3_fixes, "resolve_bid_date", return_value={"iso": "2026-11-03"}):
            with self.assertRaises(ValueError):
                self.entry.prepare()
        after = {str(p.relative_to(self.work)): p.read_bytes() for p in self.work.rglob("*") if p.is_file()}
        self.assertEqual(after, snapshot)


class CeilingBoundaryTests(unittest.TestCase):
    def test_swapped_quantity_and_unit_price_headers_cannot_pass_product_validation(self):
        from ceiling_prepare import validate_ceiling_csv
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ceiling.csv"
            path.write_text("限价\n序号,名称,参数,单位,数量,单价,合价\n1,仪器,,台,2,10,20\n", encoding="utf-8")
            self.assertEqual(validate_ceiling_csv(path, 20)["items"][0]["qty"], "2")
            # Both arrangements multiply to 20; only column semantics reveals the error.
            path.write_text("限价\n序号,名称,参数,单位,单价,数量,合价\n1,仪器,,台,10,2,20\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_ceiling_csv(path, 20)


if __name__ == "__main__":
    unittest.main()

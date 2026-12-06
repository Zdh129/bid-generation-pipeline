"""纯决策接口边界；真实旧链逐字段对照须显式配置本机材料目录。"""
from __future__ import annotations

import ast
import copy
import hashlib
import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from decision_engine import evaluate, review_matches


class DecisionEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.proof = Path(self.temp.name) / "proof.pdf"
        self.proof.write_bytes(b"unchanged original source")
        self.sha = hashlib.sha256(self.proof.read_bytes()).hexdigest()
        self.j = {
            "id": "new-project-clause", "device_seq": 91, "param_n": 2, "star": True,
            "req_text": "容量不得低于100毫升", "verdict": "待确认", "reason": "待逐条核验",
            "v8_deviation": None, "offered_text": "容量120毫升",
            "evidence": [{"file": "proof.pdf", "page": 1, "snippet": "容量120毫升",
                          "source_path": str(self.proof), "source_sha256": self.sha}],
            "offered_components": [{"text": "容量120毫升", "source_sha256": self.sha}],
            "unknown_audit_extension": {"items": ["原始审计值"]},
        }
        self.review = {
            "id": self.j["id"], "device_seq": 91, "req_text": self.j["req_text"],
            "verdict": "正偏离", "status": "approved", "reviewed_by": "本项目复核人",
            "reviewed_at": "2026-11-25", "reason": "原文件逐条核实容量数值",
            "evidence": copy.deepcopy(self.j["evidence"]),
        }
        self.project = {"deviation_policy": {"positive_as_no_deviation": True, "source": "本项目用户选择"}}

    def resolve(self, file):
        return self.proof if file in ("proof.pdf", str(self.proof)) else None

    def run_engine(self, judgements=None, project=None, reviews=None, resolver=None):
        return evaluate(judgements if judgements is not None else [self.j],
                        project=project if project is not None else self.project,
                        reviews=reviews if reviews is not None else [],
                        source_resolver=resolver if resolver is not None else self.resolve)

    def test_preserves_raw_offer_evidence_and_all_unknown_fields(self):
        result = self.run_engine()
        expected = copy.deepcopy(self.j)
        expected["r10_excluded"] = False
        self.assertEqual(result["judgements"], [expected])
        self.assertEqual(result["trace"][0]["final_verdict"], "待确认")
        self.assertEqual(result["summary"]["pending_after"], [self.j["id"]])

    def test_evaluate_does_not_modify_any_input_or_return_input_aliases(self):
        inputs = ([self.j], self.project, [self.review])
        original = copy.deepcopy(inputs)
        result = self.run_engine(inputs[0], inputs[1], inputs[2])
        self.assertEqual(inputs, original)
        result["judgements"][0]["evidence"][0]["snippet"] = "修改返回值"
        result["judgements"][0]["reviewed_decision"]["evidence"][0]["snippet"] = "修改返回复核"
        result["summary"]["deviation_policy"]["source"] = "修改返回政策"
        self.assertEqual(inputs, original)

    def test_repeated_calls_are_identical_and_cross_project_calls_do_not_leak(self):
        self.j["verdict"] = "正偏离"
        first = self.run_engine()
        second_project = self.run_engine(project={})
        third = self.run_engine()
        self.assertEqual(first, third)
        self.assertEqual(first["judgements"][0]["verdict"], "无偏离")
        self.assertEqual(second_project["judgements"][0]["verdict"], "正偏离")
        self.assertEqual(second_project["summary"]["deviation_policy_log"], [])
        self.assertEqual(second_project["summary"]["deviation_policy"], {})

    def test_positive_policy_changes_label_without_changing_technical_values(self):
        self.j["verdict"] = "正偏离"
        result = self.run_engine()
        actual = result["judgements"][0]
        self.assertEqual(actual["verdict"], "无偏离")
        self.assertEqual(actual["offered_text"], self.j["offered_text"])
        self.assertEqual(actual["offered_components"], self.j["offered_components"])
        self.assertEqual(actual["evidence"], self.j["evidence"])
        self.assertEqual(actual["deviation_policy_applied"]["source"], "本项目用户选择")

    def test_only_boolean_true_enables_positive_policy(self):
        self.j["verdict"] = "正偏离"
        for value in (False, None, "true", 1):
            with self.subTest(value=value):
                project = {"deviation_policy": {"positive_as_no_deviation": value}}
                self.assertEqual(self.run_engine(project=project)["judgements"][0]["verdict"], "正偏离")

    def test_policy_does_not_change_negative_pending_or_conflicted_positive(self):
        for verdict, flags in (("负偏离", {}), ("待确认", {}), ("无证据待确认", {}),
                               ("正偏离", {"source_conflict": True}),
                               ("正偏离", {"needs_project_confirmation": True})):
            with self.subTest(verdict=verdict, flags=flags):
                j = {**self.j, "verdict": verdict, **flags}
                actual = self.run_engine([j])["judgements"][0]
                self.assertEqual(actual["verdict"], verdict)
                self.assertNotIn("deviation_policy_applied", actual)

    def test_unique_verified_review_has_priority_over_expression_policy(self):
        result = self.run_engine(reviews=[self.review])
        actual = result["judgements"][0]
        self.assertEqual(actual["verdict"], "正偏离")
        self.assertEqual(actual["reviewed_decision"], self.review)
        self.assertEqual(actual["r7_rule"], "项目人工复核")
        application = result["trace"][0]["review_application"]
        self.assertEqual(application, {"candidate_count": 1, "matched_count": 1, "applied": True, "decision_index": 0})
        self.assertFalse(result["trace"][0]["policy_events"][0]["applied"])

    def test_reviewed_negative_or_pending_is_not_rewritten_by_policy(self):
        for verdict in ("负偏离", "待确认"):
            with self.subTest(verdict=verdict):
                review = {**self.review, "verdict": verdict}
                actual = self.run_engine(reviews=[review])["judgements"][0]
                self.assertEqual(actual["verdict"], verdict)

    def test_response_vocabulary_and_empty_verdict_match_legacy(self):
        for before, expected in (("响应", "无偏离"), ("", "待确认"), (None, "待确认")):
            with self.subTest(before=before):
                j = {**self.j, "verdict": before}
                self.assertEqual(self.run_engine([j])["judgements"][0]["verdict"], expected)
        review = {**self.review, "verdict": "响应"}
        result = self.run_engine(reviews=[review])
        self.assertEqual(result["judgements"][0]["verdict"], "无偏离")
        self.assertEqual(result["judgements"][0]["reviewed_decision"]["verdict"], "响应")

    def test_required_approval_metadata_cannot_be_empty(self):
        for field, value in (("status", "pending"), ("reviewed_by", "  "),
                             ("reviewed_at", ""), ("reason", None), ("verdict", "通过")):
            with self.subTest(field=field):
                review = {**self.review, field: value}
                result = self.run_engine(reviews=[review])
                self.assertEqual(result["judgements"][0]["verdict"], "待确认")
                self.assertFalse(result["trace"][0]["review_application"]["applied"])

    def test_device_original_text_and_optional_id_are_strictly_bound(self):
        for field, value in (("device_seq", 92), ("req_text", "容量不得低于10毫升"), ("id", "another-id")):
            with self.subTest(field=field):
                review = {**self.review, field: value}
                matched, _ = review_matches(self.j, review, source_resolver=self.resolve)
                self.assertFalse(matched)
        no_id = copy.deepcopy(self.review)
        del no_id["id"]
        self.assertTrue(review_matches(self.j, no_id, source_resolver=self.resolve)[0])

    def test_only_legacy_whitespace_normalization_is_allowed(self):
        review = {**self.review, "req_text": "  容量不得低于100毫升\n"}
        self.assertTrue(review_matches(self.j, review, source_resolver=self.resolve)[0])
        review["req_text"] = "容量不得低于１００毫升"
        self.assertFalse(review_matches(self.j, review, source_resolver=self.resolve)[0])

    def test_review_requires_matching_evidence_file_physical_page_and_snippet(self):
        for field, value in (("file", "another.pdf"), ("page", 2), ("page", 0), ("page", "1.0"),
                             ("snippet", "容量110毫升"), ("snippet", ""), ("source_path", "/different/source.pdf")):
            with self.subTest(field=field, value=value):
                review = copy.deepcopy(self.review)
                review["evidence"][0][field] = value
                matched, _ = review_matches(self.j, review, source_resolver=self.resolve)
                self.assertFalse(matched)

    def test_empty_or_malformed_evidence_cannot_approve_review(self):
        for evidence in (None, [], {}, [None], ["not a source"]):
            with self.subTest(evidence=evidence):
                review = {**self.review, "evidence": evidence}
                self.assertFalse(review_matches(self.j, review, source_resolver=self.resolve)[0])

    def test_review_must_copy_current_source_sha_when_present(self):
        for sha in (None, "", "0" * 64):
            with self.subTest(sha=sha):
                review = copy.deepcopy(self.review)
                review["evidence"][0]["source_sha256"] = sha
                matched, why = review_matches(self.j, review, source_resolver=self.resolve)
                self.assertFalse(matched)
                self.assertIn("source_sha256", why)

    def test_source_hash_is_rechecked_against_actual_file_bytes(self):
        self.proof.write_bytes(b"changed after recognition")
        result = self.run_engine(reviews=[self.review])
        self.assertEqual(result["judgements"][0]["verdict"], "待确认")
        self.assertIn("SHA256已变化", result["trace"][0]["review_checks"][0]["reason"])

    def test_source_without_any_recorded_hash_keeps_legacy_existence_check(self):
        j = copy.deepcopy(self.j)
        review = copy.deepcopy(self.review)
        del j["evidence"][0]["source_sha256"]
        del review["evidence"][0]["source_sha256"]
        result = self.run_engine([j], reviews=[review])
        self.assertEqual(result["judgements"][0]["verdict"], "正偏离")

    def test_missing_resolved_file_rejects_review(self):
        result = self.run_engine(reviews=[self.review], resolver=lambda _: None)
        self.assertEqual(result["judgements"][0]["verdict"], "待确认")
        self.assertIn("不存在", result["trace"][0]["review_checks"][0]["reason"])

    def test_resolver_failure_propagates_instead_of_silent_approval_or_fallback(self):
        def failed(_):
            raise OSError("source resolution failed")
        with self.assertRaisesRegex(OSError, "source resolution failed"):
            self.run_engine(reviews=[self.review], resolver=failed)

    def test_multiple_candidates_are_pending_even_when_each_individually_matches(self):
        result = self.run_engine(reviews=[self.review, copy.deepcopy(self.review)])
        self.assertEqual(result["judgements"][0]["verdict"], "待确认")
        self.assertEqual(result["trace"][0]["review_application"]["matched_count"], 2)
        self.assertFalse(result["trace"][0]["review_application"]["applied"])

    def test_valid_and_invalid_candidates_still_require_unambiguous_review(self):
        invalid = {**self.review, "status": "pending"}
        result = self.run_engine(reviews=[self.review, invalid])
        self.assertEqual(result["judgements"][0]["verdict"], "待确认")
        self.assertEqual(result["trace"][0]["review_application"]["matched_count"], 1)
        self.assertFalse(result["trace"][0]["review_application"]["applied"])

    def test_unmatched_review_is_reported_without_modifying_other_project_clause(self):
        review = {**self.review, "device_seq": 92}
        result = self.run_engine(reviews=[review])
        self.assertEqual(result["judgements"][0]["verdict"], "待确认")
        self.assertEqual(result["trace"][-1]["type"], "unmatched_review")
        self.assertEqual(result["summary"]["reviewed_decisions"][0]["matched"], False)

    def test_reference_labels_are_statistics_only(self):
        j = {**self.j, "verdict": "负偏离", "v8_deviation": "响应"}
        result = self.run_engine([j])
        self.assertEqual(result["judgements"][0]["verdict"], "负偏离")
        self.assertEqual(result["trace"][0]["base"]["v8"], "响应")
        self.assertEqual(result["trace"][0]["legacy_row"]["v8"], "无偏离")
        self.assertEqual(result["summary"]["v8_agree_after"], 0)
        self.assertEqual(result["summary"]["r10_consistency"]["after"]["未提供，不计入"], 0)

    def test_empty_input_has_no_state_or_invented_reference_rate(self):
        self.run_engine(reviews=[self.review])
        result = self.run_engine([], project={})
        self.assertEqual(result["judgements"], [])
        self.assertEqual(result["trace"], [])
        self.assertEqual(result["summary"]["n"], 0)
        self.assertIsNone(result["summary"]["v8_agree_after"])
        self.assertIsNone(result["summary"]["r10_consistency"]["after"]["rate"])

    def test_malformed_review_container_is_rejected(self):
        for reviews in (None, {}, "work/reviews.json", [None]):
            with self.subTest(reviews=reviews), self.assertRaisesRegex(ValueError, "对象列表"):
                evaluate([self.j], project={}, reviews=reviews, source_resolver=self.resolve)

    def test_no_config_or_work_reads_without_source_review(self):
        def forbidden(_):
            raise AssertionError("无复核不得解析文件")
        with patch.object(Path, "open", side_effect=AssertionError("不得读取配置或work")):
            self.run_engine(resolver=forbidden)

    def test_engine_does_not_import_legacy_layers_or_config_readers(self):
        tree = ast.parse((ROOT / "tools" / "decision_engine.py").read_text(encoding="utf-8"))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.append(node.module or "")
        self.assertFalse(any(name.startswith("bid_r") or name == "repo_paths" for name in imported))


@unittest.skipUnless(os.environ.get("BID_DECISION_PARITY_WORK"), "未显式配置本机旧链真实材料，跳过真实parity")
class RealDecisionParityTests(unittest.TestCase):
    def test_real_judgements_summary_and_every_legacy_audit_log_are_identical(self):
        work = Path(os.environ["BID_DECISION_PARITY_WORK"])
        data = json.loads((work / "deviation_judgements.json").read_text(encoding="utf-8"))
        original_judgements = data["judgements"]
        legacy = importlib.import_module("bid_r10_fixes")
        layer9 = importlib.import_module("bid_r9b_fixes")
        layer8 = importlib.import_module("bid_r8_fixes")
        layer7 = importlib.import_module("bid_r7_fixes")
        paths = importlib.import_module("repo_paths")
        project = paths.load_project(ROOT)
        reviews = layer9._load_reviews()
        inputs = (original_judgements, project, reviews)
        snapshot = copy.deepcopy(inputs)
        expected = legacy.apply_overlay(original_judgements)
        summary = copy.deepcopy(legacy.summary())
        logs = copy.deepcopy({"base": layer7.OVERLAY_LOG, "intermediate": layer8.LOG,
                              "legacy_row": layer9.LOG, "exclusion": legacy.LOG10,
                              "review": layer9.REVIEW_LOG, "policy": layer9.POLICY_LOG})
        actual = evaluate(original_judgements, project=project, reviews=reviews, source_resolver=layer9._source_path)
        self.assertEqual(actual["judgements"], expected)
        self.assertEqual(actual["summary"], summary)
        traces = [row for row in actual["trace"] if row["type"] == "judgement"]
        for key in ("base", "intermediate", "legacy_row", "exclusion"):
            with self.subTest(log=key):
                self.assertEqual([row[key] for row in traces], logs[key])
        checks = [check for row in traces for check in row["review_checks"]]
        checks += [{key: row[key] for key in ("decision_index", "matched", "reason")}
                   for row in actual["trace"] if row["type"] == "unmatched_review"]
        self.assertEqual(checks, logs["review"])
        self.assertEqual([event for row in traces for event in row["policy_events"]], logs["policy"])
        self.assertEqual(inputs, snapshot)
        self.assertEqual(actual, evaluate(original_judgements, project=project, reviews=reviews,
                                          source_resolver=layer9._source_path))


if __name__ == "__main__":
    unittest.main()

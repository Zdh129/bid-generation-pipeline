"""TOC boundaries come from content in both continuous and Roman pagination."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import verify_toc


class Page:
    def __init__(self, text):
        self.text = text

    def get_text(self, *args, **kwargs):
        return self.text

    def search_for(self, text):
        return [object()] if "".join(text.split()) in "".join(self.text.split()) else []


class Pdf:
    def __init__(self, texts):
        self.pages = [Page(text) for text in texts]
        self.page_count = len(texts)
        self.landscape_pages = []
        self.closed = False

    def __iter__(self):
        return iter(self.pages)

    def __getitem__(self, index):
        return self.pages[index]

    def close(self):
        self.closed = True


class VerifyTocTests(unittest.TestCase):
    def verify(self, texts, labels):
        pdf = Pdf(texts)
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(verify_toc, "open_pdf", return_value=pdf), \
             mock.patch.object(verify_toc, "footer_labels", return_value=labels):
            result = verify_toc.verify(Path(directory) / "fixture.pdf", Path(directory) / "report.json")
        self.assertTrue(pdf.closed)
        return result

    def labels(self, values):
        return [{"page": i + 1, "kind": kind, "n": number} for i, (kind, number) in enumerate(values)]

    def fixture34(self, roman=False):
        titles = [f"{i}、核查章节{i}" for i in range(1, 35)]
        body_number = 1 if roman else 4
        entries = [f"{title}..............................{body_number}" for title in titles]
        texts = ["封面", "目录\n" + "\n".join(entries[:20]), "\n".join(entries[20:]), "\n".join(titles)]
        labels = self.labels([(None, None), ("roman", 1), ("roman", 2), ("arabic", 1)] if roman else
                             [(None, None), ("arabic", 2), ("arabic", 3), ("arabic", 4)])
        return texts, labels

    def test_continuous_arabic_toc_verifies_all_34_entries(self):
        report = self.verify(*self.fixture34())
        self.assertEqual(report["toc_pdf_pages"], [2, 3])
        self.assertEqual(report["front_matter_pages"], 3)
        self.assertEqual((report["n_toc"], report["n_match"]), (34, 34))
        self.assertEqual(report["accuracy"], 1)
        self.assertTrue(report["passed"])
        self.assertEqual(report["pagination_mode"], "continuous_arabic")

    def test_roman_front_toc_still_verifies_all_34_entries(self):
        report = self.verify(*self.fixture34(roman=True))
        self.assertEqual(report["toc_pdf_pages"], [2, 3])
        self.assertEqual((report["n_toc"], report["n_match"]), (34, 34))
        self.assertTrue(report["passed"])
        self.assertEqual(report["pagination_mode"], "roman_front_matter")

    def test_short_continuation_is_not_mistaken_for_its_missing_body_heading(self):
        texts = ["封面", "目录\n1、正文........4", "2、缺失章节 .. 3", "1、正文\n实际正文"]
        labels = self.labels([(None, None), ("arabic", 2), ("arabic", 3), ("arabic", 4)])
        report = self.verify(texts, labels)
        self.assertEqual(report["toc_pdf_pages"], [2, 3])
        self.assertEqual(report["n_toc"], 2)
        self.assertEqual(report["n_match"], 1)
        self.assertIsNone(report["rows"][1]["actual_pdf_page"])
        self.assertFalse(report["passed"])

    def test_one_wrong_page_prevents_34_of_34_pass(self):
        texts, labels = self.fixture34()
        texts[1] = texts[1].replace("1、核查章节1..............................4", "1、核查章节1..............................99")
        report = self.verify(texts, labels)
        self.assertEqual((report["n_toc"], report["n_match"]), (34, 33))
        self.assertFalse(report["passed"])

    def test_no_toc_is_not_zero_entry_success_and_accuracy_is_none(self):
        report = self.verify(["封面", "1、正文\n正文内容"], self.labels([(None, None), ("arabic", 2)]))
        self.assertEqual(report["n_toc"], 0)
        self.assertEqual(report["n_match"], 0)
        self.assertIsNone(report["accuracy"])
        self.assertFalse(report["passed"])
        self.assertIn("failure_reason", report)
        with mock.patch.object(verify_toc, "verify", return_value=report), redirect_stdout(io.StringIO()):
            self.assertEqual(verify_toc.main(Path("fixture.pdf")), 1)

    def test_leader_group_can_locate_toc_without_a_printed_title(self):
        texts = ["封面", "第一章........3\n第二章........3\n第三章........3", "第一章\n第二章\n第三章"]
        report = self.verify(texts, self.labels([(None, None), ("arabic", 2), ("arabic", 3)]))
        self.assertEqual(report["toc_pdf_pages"], [2])
        self.assertEqual((report["n_toc"], report["n_match"]), (3, 3))
        self.assertTrue(report["passed"])

    def test_unlabelled_body_page_cannot_satisfy_numeric_toc_reference(self):
        texts = ["目录\n1、正文........2", "1、正文"]
        report = self.verify(texts, self.labels([("arabic", 1), (None, None)]))
        self.assertEqual(report["n_match"], 0)
        self.assertFalse(report["passed"])


if __name__ == "__main__":
    unittest.main()

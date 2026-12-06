"""Calibration uses each image's exact section and explicit pagination intent."""
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

from docx import Document
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_layout
from pdf_safe import Rect


class Page:
    def __init__(self, caption):
        self.caption = caption
        self.rect = Rect(0, 0, 600, 800)

    def get_text(self, *args):
        return self.caption

    def search_for(self, text):
        if text != self.caption:
            return []
        return [Rect(80, 500, 400, 520)]


class Pdf:
    def __init__(self, captions=("图 1 甲", "图 2 乙")):
        self.pages = [Page(caption) for caption in captions]

    def __iter__(self):
        return iter(self.pages)

    def __getitem__(self, index):
        return self.pages[index]


def image_doc():
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Pt(600), Pt(800)
    section.left_margin = section.right_margin = Pt(80)
    section.top_margin = section.bottom_margin = Pt(50)
    doc.add_picture(str(ROOT / "examples/assets/fig_demo.png"), width=Pt(400))
    doc.add_paragraph("图 1 甲")
    section = doc.add_section(WD_SECTION.NEW_PAGE)
    section.left_margin = section.right_margin = Pt(40)
    doc.add_picture(str(ROOT / "examples/assets/fig_demo.png"), width=Pt(500))
    doc.add_paragraph("图 2 乙")
    return doc


def image_info(page, left, width, height=240):
    return {"page": page, "xref": page, "rect": Rect(left, 100, left+width, 100+height),
            "width_pt": width, "height_pt": height, "wpx": 1500, "hpx": 900}


def number_type(section, fmt, start=None):
    previous = section._sectPr.find(qn("w:pgNumType"))
    if previous is not None:
        section._sectPr.remove(previous)
    node = OxmlElement("w:pgNumType")
    node.set(qn("w:fmt"), fmt)
    if start is not None:
        node.set(qn("w:start"), str(start))
    section._sectPr.append(node)


def continuous_doc():
    doc = Document()
    doc.add_paragraph("封面")
    doc.add_section(WD_SECTION.NEW_PAGE)
    for index, section in enumerate(doc.sections):
        section.different_first_page_header_footer = index == 0
        number_type(section, "decimal", 1 if index == 0 else None)
    return doc


def labels(values):
    return [{"page": i+1, "kind": kind, "n": value} for i, (kind, value) in enumerate(values)]


class SectionImageTests(unittest.TestCase):
    def check(self, infos, pdf=None):
        ctx = SimpleNamespace(doc=image_doc(), pdf=pdf or Pdf())
        with mock.patch.object(check_layout, "pdf_images_info", return_value=infos):
            bounds = check_layout.check_img_003(ctx)
            width = check_layout.check_img_005(ctx)
        return bounds, width

    def test_images_fit_their_own_narrow_and_wide_sections(self):
        bounds, width = self.check([image_info(1, 80, 400), image_info(2, 40, 500, 300)])
        self.assertTrue(bounds["passed"])
        self.assertTrue(width["passed"])
        self.assertEqual(bounds["mapping_method"], "inline_order_pixel_size_unique_caption")

    def test_real_overflow_in_narrow_section_is_not_excused_by_larger_section(self):
        # 450 exceeds this image's 440pt section, although the next allows 520pt.
        bounds, width = self.check([image_info(1, 80, 450), image_info(2, 40, 500, 300)])
        self.assertFalse(bounds["passed"])
        self.assertFalse(width["passed"])
        self.assertFalse(bounds.get("not_applicable", False))

    def test_shifted_image_still_fails_bounds_even_when_width_fits(self):
        bounds, width = self.check([image_info(1, 60, 400), image_info(2, 40, 500, 300)])
        self.assertFalse(bounds["passed"])
        self.assertTrue(width["passed"])

    def test_count_or_caption_identity_mismatch_is_explicitly_uncheckable(self):
        wrong_pixels = [image_info(1, 80, 400), image_info(2, 40, 500)]
        wrong_pixels[0]["wpx"] = 17
        for infos, pdf in (([image_info(1, 80, 400)], Pdf()),
                           ([image_info(1, 80, 400), image_info(2, 40, 500)], Pdf(("图 9 陌生", "图 2 乙"))),
                           (wrong_pixels, Pdf())):
            with self.subTest(count=len(infos), captions=[p.caption for p in pdf]):
                bounds, width = self.check(infos, pdf)
                self.assertTrue(bounds["not_applicable"])
                self.assertTrue(width["not_applicable"])
                self.assertTrue(bounds["mapping_error"])

    def test_neighbor_page_caption_keeps_identity_but_remains_layout_diagnostic(self):
        class ContinuationPage(Page):
            def search_for(self, text):
                return [Rect(80, 20, 400, 40)] if text == "图 1 甲" else [Rect(80, 500, 400, 520)]
        pdf = Pdf()
        pdf.pages = [Page(""), ContinuationPage("图 1 甲\n图 2 乙")]
        bounds, width = self.check([image_info(1, 80, 400), image_info(2, 40, 500, 300)], pdf)
        self.assertTrue(bounds["passed"])
        self.assertTrue(width["passed"])
        self.assertEqual(len(bounds["caption_page_mismatch"]), 1)
        self.assertEqual(bounds["caption_page_mismatch"][0]["image_pdf_page"], 1)
        self.assertEqual(bounds["caption_page_mismatch"][0]["caption_pdf_page"], 2)


class PaginationDesignTests(unittest.TestCase):
    def check(self, page_labels, doc=None):
        ctx = SimpleNamespace(doc=doc if doc is not None else continuous_doc(), pdf=object(), labels=page_labels)
        return check_layout.check_pgn_003(ctx)

    def test_hidden_cover_continuous_decimal_shows_two_then_three(self):
        result = self.check(labels([(None, None), ("arabic", 2), ("arabic", 3)]))
        self.assertTrue(result["passed"])
        self.assertEqual(result["pagination_design"], "continuous_hidden_cover")

    def test_wrong_first_number_restart_and_visible_cover_still_fail(self):
        cases = ([(None, None), ("arabic", 99), ("arabic", 100)],
                 [(None, None), ("arabic", 1), ("arabic", 2)],
                 [(None, None), ("arabic", 2), ("arabic", 9)],
                 [("arabic", 1), ("arabic", 2), ("arabic", 3)])
        for values in cases:
            with self.subTest(values=values):
                self.assertFalse(self.check(labels(values))["passed"])

    def test_invalid_docx_restart_does_not_fall_back_to_body_one_rule(self):
        doc = continuous_doc()
        number_type(doc.sections[1], "decimal", 1)
        result = self.check(labels([(None, None), ("arabic", 1), ("arabic", 2)]), doc)
        self.assertFalse(result["passed"])

    def test_roman_front_matter_body_still_starts_at_one(self):
        doc = Document()
        doc.add_section(WD_SECTION.NEW_PAGE)
        doc.add_section(WD_SECTION.NEW_PAGE)
        number_type(doc.sections[1], "upperRoman", 1)
        number_type(doc.sections[2], "decimal", 1)
        prefix = [(None, None), ("roman", 1), ("roman", 2)]
        self.assertTrue(self.check(labels(prefix + [("arabic", 1)]), doc)["passed"])
        self.assertFalse(self.check(labels(prefix + [("arabic", 2)]), doc)["passed"])


if __name__ == "__main__":
    unittest.main()

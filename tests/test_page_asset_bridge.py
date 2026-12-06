"""Verified external page assets are consumed without running OCR or editing images."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from page_asset_bridge import PageAssetError, load_page_asset, validate_page_assets


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PageAssetBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.package = self.root / "package"
        self.package.mkdir()
        self.source = self.package / "original.pdf"
        # Empty pages are hermetic fixtures, not new business/source material.
        with pdfium.PdfDocument.new() as document:
            for _ in range(2):
                document.new_page(200, 300).close()
            document.save(self.source)
        self.handoff = self.root / "handoff"
        (self.handoff / "assets").mkdir(parents=True)
        self.image = self.handoff / "assets" / "corrected.png"
        shutil.copyfile(ROOT / "examples/assets/fig_demo.png", self.image)
        self.manifest = self.handoff / "handoff.json"
        self.work = self.root / "work"
        self.work.mkdir()
        self.source_sha, self.image_sha = sha(self.source), sha(self.image)
        self.inventory = [{"source_file": "original.pdf", "path": str(self.source),
                           "source_sha256": self.source_sha, "page_count": 2}]
        self.page = {"page": 1, "verification_status": "human_verified", "needs_review": False,
                     "confidence": 0.99,
                     "rendered_image": {"path": "assets/corrected.png", "sha256": self.image_sha,
                                        "full_page": True, "deskew_applied": True}}
        self.payload = {"documents": [{"source_file": "original.pdf", "source_sha256": self.source_sha,
                                       "pages": [self.page]}]}

    def tearDown(self):
        self.temp.cleanup()

    def validate(self, payload=None, inventory=None):
        self.manifest.write_text(json.dumps(payload if payload is not None else self.payload), encoding="utf-8")
        return validate_page_assets(self.manifest, inventory if inventory is not None else self.inventory)

    def index(self, rows):
        (self.work / "page_assets.json").write_text(json.dumps({"assets": rows}), encoding="utf-8")

    def test_verified_full_page_loads_and_neither_original_nor_image_changes(self):
        rows = self.validate()
        self.assertEqual(len(rows), 1)
        record = rows[0]
        for required in ("source_file", "source_path", "source_sha256", "page", "image_path", "image_sha256", "deskew_applied"):
            self.assertIn(required, record)
        self.assertEqual(record["source_path"], str(self.source.resolve()))
        self.assertTrue(record["deskew_applied"])
        self.assertEqual(record["source_page_count"], 2)
        self.assertGreater(record["width_px"], 0)
        self.assertGreater(record["height_px"], 0)
        self.index(rows)
        self.assertEqual(load_page_asset(self.work, self.source, 1), self.image.resolve())
        self.assertIsNone(load_page_asset(self.work, self.source, 2))
        self.assertEqual(sha(self.source), self.source_sha)
        self.assertEqual(sha(self.image), self.image_sha)

    def test_missing_or_empty_index_and_text_only_handoff_have_no_replacements(self):
        self.assertIsNone(load_page_asset(self.work, self.source, 1))
        self.index([])
        self.assertIsNone(load_page_asset(self.work, self.source, 1))
        payload = deepcopy(self.payload)
        payload["documents"][0]["pages"][0].pop("rendered_image")
        payload["documents"][0]["pages"][0]["verification_status"] = "unverified"
        self.assertEqual(self.validate(payload), [])

    def test_single_document_wrapper_and_auto_passed_threshold_are_supported(self):
        document = deepcopy(self.payload["documents"][0])
        metadata = {key: document.pop(key) for key in ("source_file", "source_sha256")}
        document["document"] = metadata
        document["pages"][0].update(verification_status="auto_passed", confidence=0.8)
        self.assertEqual(self.validate(document)[0]["confidence"], 0.8)

    def test_unknown_source_missing_or_changed_source_hash_is_rejected(self):
        for mode in ("unknown", "missing_manifest_sha", "wrong_manifest_sha", "wrong_inventory_sha", "wrong_inventory_pages", "misnamed_inventory"):
            with self.subTest(mode=mode):
                payload, inventory = deepcopy(self.payload), deepcopy(self.inventory)
                if mode == "unknown":
                    payload["documents"][0]["source_file"] = "other.pdf"
                elif mode == "missing_manifest_sha":
                    payload["documents"][0].pop("source_sha256")
                elif mode == "wrong_manifest_sha":
                    payload["documents"][0]["source_sha256"] = "0" * 64
                elif mode == "wrong_inventory_sha":
                    inventory[0]["source_sha256"] = "0" * 64
                elif mode == "wrong_inventory_pages":
                    inventory[0]["page_count"] = 3
                else:
                    inventory[0]["source_file"] = "alias.pdf"
                    payload["documents"][0]["source_file"] = "alias.pdf"
                with self.assertRaises(PageAssetError):
                    self.validate(payload, inventory)

    def test_source_pages_are_positive_in_range_and_unique(self):
        for number in (0, -1, True, "1", 3):
            with self.subTest(page=number):
                payload = deepcopy(self.payload)
                payload["documents"][0]["pages"][0]["page"] = number
                with self.assertRaises(PageAssetError):
                    self.validate(payload)
        payload = deepcopy(self.payload)
        payload["documents"][0]["pages"].append(deepcopy(payload["documents"][0]["pages"][0]))
        with self.assertRaises(PageAssetError):
            self.validate(payload)
        payload = deepcopy(self.payload)
        payload["documents"].append(deepcopy(payload["documents"][0]))
        with self.assertRaises(PageAssetError):
            self.validate(payload)

    def test_remote_absolute_and_parent_paths_cannot_supply_images(self):
        for name in ("https://example.com/image.png", "file:///tmp/image.png", "data:image/png;base64,AAAA",
                     "//server/share/image.png", str(self.image), "../outside.png"):
            with self.subTest(path=name):
                payload = deepcopy(self.payload)
                payload["documents"][0]["pages"][0]["rendered_image"]["path"] = name
                with self.assertRaises(PageAssetError):
                    self.validate(payload)

    def test_image_symlink_cannot_escape_handoff_directory(self):
        outside = self.root / "outside.png"
        shutil.copyfile(self.image, outside)
        link = self.handoff / "assets" / "escape.png"
        link.symlink_to(outside)
        payload = deepcopy(self.payload)
        payload["documents"][0]["pages"][0]["rendered_image"]["path"] = "assets/escape.png"
        with self.assertRaises(PageAssetError):
            self.validate(payload)

    def test_image_hash_is_mandatory_and_bytes_must_really_decode(self):
        for value in (None, "", "bad", "0" * 64):
            with self.subTest(hash=value):
                payload = deepcopy(self.payload)
                payload["documents"][0]["pages"][0]["rendered_image"]["sha256"] = value
                with self.assertRaises(PageAssetError):
                    self.validate(payload)
        self.image.write_bytes(b"not an actual image")
        payload = deepcopy(self.payload)
        payload["documents"][0]["pages"][0]["rendered_image"]["sha256"] = sha(self.image)
        with self.assertRaisesRegex(PageAssetError, "解码"):
            self.validate(payload)

    def test_unverified_rejected_review_and_low_confidence_pages_cannot_supply_output(self):
        mutations = [{"verification_status": status} for status in (None, "unverified", "needs_review", "rejected", "approved")]
        mutations += [{"needs_review": True}, {"needs_review": "false"}]
        mutations += [{"confidence": score} for score in (0.79, -1, 1.1, True, float("nan"))]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                payload = deepcopy(self.payload)
                payload["documents"][0]["pages"][0].update(mutation)
                with self.assertRaises(PageAssetError):
                    self.validate(payload)

    def test_image_or_document_review_flags_cannot_override_verified_page(self):
        for location in ("image", "document"):
            with self.subTest(location=location):
                payload = deepcopy(self.payload)
                target = (payload["documents"][0]["pages"][0]["rendered_image"] if location == "image"
                          else payload["documents"][0])
                target.update(verification_status="needs_review", needs_review=True)
                with self.assertRaises(PageAssetError):
                    self.validate(payload)

    def test_cropped_or_ambiguous_deskew_assets_are_rejected(self):
        for change in ({"full_page": False}, {"full_page": "true"}, {"deskew_applied": None}, {"deskew_applied": "true"}):
            with self.subTest(change=change):
                payload = deepcopy(self.payload)
                payload["documents"][0]["pages"][0]["rendered_image"].update(change)
                with self.assertRaises(PageAssetError):
                    self.validate(payload)

    def test_loader_rechecks_original_source_hash(self):
        self.index(self.validate())
        self.source.write_bytes(self.source.read_bytes() + b"changed since recognition")
        with self.assertRaisesRegex(PageAssetError, "来源内容已变化"):
            load_page_asset(self.work, self.source, 1)

    def test_loader_rechecks_image_hash_instead_of_silently_falling_back(self):
        self.index(self.validate())
        self.image.write_bytes(self.image.read_bytes() + b"changed asset bytes")
        with self.assertRaisesRegex(PageAssetError, "SHA256"):
            load_page_asset(self.work, self.source, 1)

    def test_loader_rechecks_page_bounds_approval_and_image_root(self):
        rows = self.validate()
        outside = self.root / "outside.png"
        shutil.copyfile(self.image, outside)
        for change, query in (({"page": 3}, 3), ({"source_page_count": 99}, 1),
                              ({"verification_status": "unverified"}, 1), ({"confidence": 0.5}, 1),
                              ({"full_page": False}, 1), ({"image_path": str(outside)}, 1)):
            with self.subTest(change=change):
                altered = deepcopy(rows)
                altered[0].update(change)
                self.index(altered)
                with self.assertRaises(PageAssetError):
                    load_page_asset(self.work, self.source, query)

    def test_loader_rejects_duplicate_or_corrupt_index(self):
        rows = self.validate()
        self.index(rows + deepcopy(rows))
        with self.assertRaises(PageAssetError):
            load_page_asset(self.work, self.source, 1)
        for value in ({"assets": "not a list"}, {"assets": [None]}, {"assets": [{}]}):
            with self.subTest(value=value):
                (self.work / "page_assets.json").write_text(json.dumps(value), encoding="utf-8")
                with self.assertRaises(PageAssetError):
                    load_page_asset(self.work, self.source, 1)


if __name__ == "__main__":
    unittest.main()

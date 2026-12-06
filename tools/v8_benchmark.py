#!/usr/bin/env python3
"""Build an evaluation-only, hash-based DOCX positive-control benchmark.

The reference is the accepted full-score answer. This module measures how a
candidate reproduces it; it neither revises the reference nor supplies prose
or table answers to the document generator.
"""
from __future__ import annotations

import argparse
from collections import Counter
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

VERSION = "1.0"
ROOT = Path(__file__).resolve().parents[1]
LABELS = {
    "项目名称": "project_name", "项目编号": "project_code", "投标人名称": "bidder_name",
    "投标人": "bidder_name", "投标日期": "bid_date", "日期": "bid_date",
    "致": "addressee", "交货期": "delivery", "质保期": "warranty",
}
NUMBER_PREFIX = r"(?:(?:\d+(?:\.\d+)*|[一二三四五六七八九十百零〇]+)[、.．)]|\((?:\d+|[一二三四五六七八九十百零〇]+)\))?"
LABEL_RX = re.compile(r"^" + NUMBER_PREFIX + r"(" + "|".join(LABELS) + r")[：:](.+)$")
QUANT_RX = re.compile(r"(?:\d+(?:\.\d+)?|[一二三四五六七八九十百]+)(?:日历日|工作日|小时|学时|分钟|年|天|次)")


def normalize_text(value: str) -> str:
    """Normalize typography and whitespace, preserving numbers and wording."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value or "")).strip()


def normalize_field_value(value: str) -> str:
    """Compare field meaning without treating signature prompts as its value.

    Numeric punctuation inside values is preserved: 2.0 must never become 20.
    Company-name parentheses are kept unless the trailing note is a signature
    or seal instruction.
    """
    value = re.sub(r"\s+", "", normalize_text(value))
    value = value.translate(str.maketrans({"。": ".", "；": ";", "，": ",", "：": ":"}))
    value = value.rstrip("_.;:—- ")
    signature_note = r"\([^)]*(?:盖章|公章|签章|签字|签名)[^)]*\)$"
    while re.search(signature_note, value):
        value = re.sub(signature_note, "", value).rstrip("_.;:—- ")
    return value


def compare_fields(expected: dict, actual: dict) -> dict:
    """Separate unique field values from positions and number of occurrences."""
    fields = {}
    for key in sorted(set(expected) | set(actual)):
        left, right = expected.get(key, []), actual.get(key, [])
        expected_values = sorted({normalize_field_value(r["value"]) for r in left})
        actual_values = sorted({normalize_field_value(r["value"]) for r in right})
        fields[key] = {
            "semantic_match": expected_values == actual_values,
            "expected_values": expected_values, "actual_values": actual_values,
            "expected_occurrences": len(left), "actual_occurrences": len(right),
            "strict_structure_match": left == right,
            "expected_locations": [r["location"] for r in left],
            "actual_locations": [r["location"] for r in right],
        }
    return fields


def _hash(value) -> str:
    if not isinstance(value, bytes):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def _heading_level(paragraph):
    style = paragraph.style
    name = style.name if style else ""
    if re.search(r"\bTOC\b|目录", name, flags=re.I):
        return None
    match = re.search(r"(?:heading|标题)\s*(\d+)", name, flags=re.I)
    if match:
        return int(match.group(1))
    # Custom styles can inherit an outline level from another style.
    for owner in [paragraph] + _style_chain(style):
        element = owner._p if isinstance(owner, Paragraph) else owner.element
        ppr = element.find(qn("w:pPr"))
        outline = ppr.find(qn("w:outlineLvl")) if ppr is not None else None
        if outline is not None:
            level = int(outline.get(qn("w:val")))
            return level + 1 if level < 9 else None
    return None


def _style_chain(style):
    out, seen = [], set()
    while style is not None and style.style_id not in seen:
        seen.add(style.style_id)
        out.append(style)
        style = style.base_style
    return out


def _font_signature(run, paragraph):
    owners = [run] + _style_chain(run.style) + _style_chain(paragraph.style)
    signature = {}
    for key in ("name", "size", "bold", "italic", "underline"):
        for owner in owners:
            val = getattr(owner.font, key, None)
            if val is not None:
                signature[key] = round(val.pt, 3) if key == "size" else (int(val) if key == "underline" else val)
                break
    for owner in owners:
        el = owner._r if hasattr(owner, "_r") else owner.element
        rpr = el.find(qn("w:rPr"))
        fonts = rpr.find(qn("w:rFonts")) if rpr is not None else None
        if fonts is not None and fonts.get(qn("w:eastAsia")):
            signature["east_asia"] = fonts.get(qn("w:eastAsia"))
            break
    return signature


def _paragraph_format(paragraph):
    owners = [paragraph] + _style_chain(paragraph.style)
    out = {}
    for key in ("alignment", "first_line_indent", "left_indent", "right_indent",
                "space_before", "space_after", "line_spacing", "line_spacing_rule",
                "keep_with_next", "keep_together", "page_break_before", "widow_control"):
        for owner in owners:
            value = getattr(owner.paragraph_format, key)
            if value is not None:
                out[key] = round(value.pt, 3) if hasattr(value, "pt") else value
                break
    out["run_formats"] = [_font_signature(r, paragraph) for r in paragraph.runs if r.text.strip()]
    return out


def extract_benchmark(docx_path: str | Path) -> dict:
    """Extract measurable reference features without storing its full text.

    Locations are zero-based DOCX paragraph/table/physical-cell positions, not
    guessed page numbers. Rendering and page geometry remain separate checks.
    """
    path = Path(docx_path).resolve()
    doc = Document(path)
    body, headings, paragraphs, tables, images, captions, commitments = [], [], [], [], [], [], []
    fields = {key: [] for key in set(LABELS.values())}
    field_seen = set()
    paragraph_locations = {}

    def observe(paragraph, location):
        paragraph_locations[paragraph._p] = location
        text = normalize_text(paragraph.text)
        if not text:
            return
        compact = re.sub(r"\s+", "", text)
        label = LABEL_RX.match(compact)
        if label:
            key, value = LABELS[label.group(1)], label.group(2)
            marker = (key, location, value)
            if marker not in field_seen:
                fields[key].append({"location": location, "value": value})
                field_seen.add(marker)
        topics = [word for word in ("交货", "质保", "响应", "处理意见", "到场", "培训", "学时") if word in compact]
        quantities = QUANT_RX.findall(compact)
        if topics and quantities:
            commitments.append({"location": location, "topics": topics, "quantities": quantities})
        style_name = paragraph.style.name if paragraph.style else ""
        if "caption" in style_name.lower() or "题注" in style_name or re.match(r"^[图表]\s*\d+", text):
            captions.append({"location": location, "text_sha256": _hash(text)})

    pi, ti = 0, 0
    for element in doc.element.body:
        if element.tag == qn("w:p"):
            paragraph = Paragraph(element, doc)
            text = normalize_text(paragraph.text)
            location = f"paragraph[{pi}]"
            observe(paragraph, location)
            if text:
                level = _heading_level(paragraph)
                if level is not None:
                    headings.append({"location": location, "level": level, "text": text})
                rec = {"location": location, "text_sha256": _hash(text),
                       "format_sha256": _hash(_paragraph_format(paragraph))}
                paragraphs.append(rec)
                body.append({"type": "paragraph", "location": location, "sha256": rec["text_sha256"]})
            pi += 1
        elif element.tag == qn("w:tbl"):
            table = Table(element, doc)
            cells = []
            for ri, tr in enumerate(element.findall(qn("w:tr"))):
                grid_col = 0
                for ci, tc in enumerate(tr.findall(qn("w:tc"))):
                    tcpr = tc.find(qn("w:tcPr"))
                    span = tcpr.find(qn("w:gridSpan")) if tcpr is not None else None
                    merge = tcpr.find(qn("w:vMerge")) if tcpr is not None else None
                    colspan = int(span.get(qn("w:val"))) if span is not None else 1
                    ps = [Paragraph(p, table) for p in tc.findall(qn("w:p"))]
                    location = f"table[{ti}].row[{ri}].cell[{ci}]"
                    text = normalize_text("\n".join(p.text for p in ps))
                    for ip, paragraph in enumerate(ps):
                        observe(paragraph, f"{location}.paragraph[{ip}]")
                    cells.append({"row": ri, "physical_col": ci, "grid_col": grid_col,
                                  "colspan": colspan, "vmerge": merge.get(qn("w:val"), "continue") if merge is not None else None,
                                  "text_sha256": _hash(text),
                                  "format_sha256": _hash([_paragraph_format(p) for p in ps])})
                    grid_col += colspan
            rec = {"location": f"table[{ti}]", "rows": len(table.rows), "grid_columns": len(table.columns), "cells": cells}
            tables.append(rec)
            body.append({"type": "table", "location": rec["location"],
                         "sha256": _hash([{k: v for k, v in cell.items() if k != "format_sha256"} for cell in cells])})
            ti += 1

    # Both DrawingML and legacy VML images, including repeated references.
    for node in doc.element.body.iter():
        rid = None
        if node.tag == qn("a:blip"):
            rid = node.get(qn("r:embed")) or node.get(qn("r:link"))
        elif node.tag.endswith("}imagedata"):
            rid = node.get(qn("r:id"))
        if not rid:
            continue
        paragraph_element = node.getparent()
        while paragraph_element is not None and paragraph_element.tag != qn("w:p"):
            paragraph_element = paragraph_element.getparent()
        location = paragraph_locations.get(paragraph_element, f"image_reference[{len(images)}]")
        rel = doc.part.rels.get(rid)
        rec = {"location": location, "relationship_id": rid, "external": bool(rel and rel.is_external)}
        if rel is None:
            rec["missing_relationship"] = True
        elif rel.is_external:
            rec["external_target_sha256"] = _hash(rel.target_ref)
        else:
            rec["asset_sha256"] = _hash(rel.target_part.blob)
            rec["content_type"] = rel.target_part.content_type
        container = node
        while container is not None and container is not paragraph_element:
            extents = container.findall(qn("wp:extent"))
            if extents:
                rec["extent_emu"] = {k: int(extents[0].get(k)) for k in ("cx", "cy")}
                break
            container = container.getparent()
        images.append(rec)
    sections = []
    for section in doc.sections:
        rec = {name: round(getattr(section, name).pt, 3) if getattr(section, name) is not None else None
               for name in ("page_width", "page_height", "top_margin", "bottom_margin", "left_margin", "right_margin", "header_distance", "footer_distance")}
        rec["start_type"] = int(section.start_type)
        sections.append(rec)
    return {
        "schema_version": VERSION,
        "purpose": "evaluation_only_positive_control",
        "reference_is_full_score": True,
        "source": {"name": path.name, "sha256": _hash(path.read_bytes())},
        "normalization": "NFKC and collapsed whitespace; numeric values preserved",
        "counts": {"paragraphs": len(paragraphs), "headings": len(headings), "tables": len(tables),
                   "physical_cells": sum(len(t["cells"]) for t in tables), "image_references": len(images),
                   "unique_images": len({i.get("asset_sha256") for i in images if i.get("asset_sha256")}), "captions": len(captions)},
        "headings": headings, "fields": fields, "quantified_commitments": commitments,
        "paragraphs": paragraphs, "body_sequence": body, "tables": tables,
        "images": images, "captions": captions, "sections": sections,
    }


def compare_docx(benchmark: dict | str | Path, candidate_docx: str | Path, *, max_differences=200) -> dict:
    """Compare against the accepted reference, reporting measurable differences."""
    if not isinstance(benchmark, dict):
        benchmark = json.loads(Path(benchmark).read_text(encoding="utf-8"))
    if benchmark.get("schema_version") != VERSION or benchmark.get("purpose") != "evaluation_only_positive_control":
        raise ValueError("不支持的阳性对照标准格式")
    actual = extract_benchmark(candidate_docx)
    differences, counts = [], Counter()

    def difference(category, location, expected, found):
        counts[category] += 1
        if len(differences) < max_differences:
            differences.append({"category": category, "location": location, "expected": expected, "actual": found})

    for name in sorted(set(benchmark["counts"]) | set(actual["counts"])):
        if benchmark["counts"].get(name) != actual["counts"].get(name):
            difference("structure", f"counts.{name}", benchmark["counts"].get(name), actual["counts"].get(name))
    categories = {
        "headings": ("headings", lambda r: {k: v for k, v in r.items() if k != "location"}),
        "paragraphs": ("paragraph_format", lambda r: r["format_sha256"]),
        "body_sequence": ("content", lambda r: (r["type"], r["sha256"])),
        "images": ("images", lambda r: {k: v for k, v in r.items() if k not in {"location", "relationship_id"}}),
        "captions": ("captions", lambda r: r["text_sha256"]),
        "sections": ("sections", lambda r: r),
        "quantified_commitments": ("commitments", lambda r: {k: v for k, v in r.items() if k != "location"}),
    }
    for key, (category, value) in categories.items():
        expected, found = benchmark[key], actual[key]
        left, right = [_hash(value(r)) for r in expected], [_hash(value(r)) for r in found]
        for operation, a, b, c, d in SequenceMatcher(a=left, b=right, autojunk=False).get_opcodes():
            if operation != "equal":
                # Hashes/locations are sufficient to locate changes without copying reference prose.
                difference(category, f"{key}[{a}:{b}]", {"count": b-a, "hashes": left[a:b]},
                           {"candidate_range": [c, d], "count": d-c, "hashes": right[c:d]})
    field_comparison = compare_fields(benchmark["fields"], actual["fields"])
    for key, field in field_comparison.items():
        if not field["semantic_match"]:
            difference("fields", f"fields.{key}", field["expected_values"], field["actual_values"])
        if not field["strict_structure_match"]:
            difference("field_occurrences", f"fields.{key}", benchmark["fields"].get(key, []), actual["fields"].get(key, []))
    for ti in range(max(len(benchmark["tables"]), len(actual["tables"]))):
        expected = benchmark["tables"][ti] if ti < len(benchmark["tables"]) else None
        found = actual["tables"][ti] if ti < len(actual["tables"]) else None
        if expected is None or found is None:
            difference("tables", f"table[{ti}]", {"present": expected is not None}, {"present": found is not None})
            continue
        for key in ("rows", "grid_columns"):
            if expected[key] != found[key]:
                difference("tables", f"table[{ti}].{key}", expected[key], found[key])
        e_cells = {(c["row"], c["physical_col"]): c for c in expected["cells"]}
        f_cells = {(c["row"], c["physical_col"]): c for c in found["cells"]}
        for row, col in sorted(set(e_cells) | set(f_cells)):
            if e_cells.get((row, col)) != f_cells.get((row, col)):
                difference("table_cells", f"table[{ti}].row[{row}].cell[{col}]", e_cells.get((row, col)), f_cells.get((row, col)))
    total = sum(counts.values())
    return {
        "schema_version": VERSION, "reference_is_full_score": True,
        "reference": benchmark["source"], "candidate": actual["source"],
        "summary": {"matches_reference": total == 0, "difference_groups": total,
                    "by_category": dict(counts), "reported_groups": len(differences),
                    "truncated": total > len(differences), "reference_counts": benchmark["counts"],
                    "candidate_counts": actual["counts"],
                    "semantic_fields_match": all(f["semantic_match"] for f in field_comparison.values()),
                    "semantic_fields_checked": sum(bool(f["expected_values"] or f["actual_values"]) for f in field_comparison.values()),
                    "semantic_fields_differing": sum(not f["semantic_match"] for f in field_comparison.values()),
                    "strict_field_structure_match": all(f["strict_structure_match"] for f in field_comparison.values())},
        "field_comparison": field_comparison,
        "differences": differences,
        "scope": "DOCX content fingerprints, structure, fields, commitments, image references and format metadata; rendered page geometry is checked separately",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="以已认可的 V8 满分标书为阳性对照，提取标准或比较候选")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--docx", help="默认读取 config/paths.json 的 v8")
    extract.add_argument("-o", "--output", required=True)
    compare = subparsers.add_parser("compare")
    compare.add_argument("--benchmark", required=True)
    compare.add_argument("--docx", required=True)
    compare.add_argument("-o", "--output", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "extract":
            if args.docx:
                source = args.docx
            else:
                from repo_paths import load_paths
                source = load_paths(ROOT)["v8"]
            report = extract_benchmark(source)
            code = 0
        else:
            report = compare_docx(args.benchmark, args.docx)
            code = 0 if report["summary"]["matches_reference"] else 1
    except Exception as exc:
        report = {"evaluation_error": {"type": type(exc).__name__, "stage": args.command}}
        code = 2
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report.get("summary", report.get("counts", report)), ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())

"""Exact source-bound group presentation modes, independent of tender answers.

Plans contain source identities and enum modes only. No reference-document
requirement/response text is read by the loader or the formatter.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

MODES = {
    "configuration": {"repeat_short", "first_full_then_raw", "first_full_then_short"},
    "technical": {"inline_first", "separate_heading"},
}
IDENTITY_KEYS = ("source_file", "source_sha256", "page", "line_span", "source_page_line_span",
                 "line_span_basis", "label_raw", "number_raw", "group_kind")


class QuoteGroupStyleError(ValueError):
    pass


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _identity(record: dict) -> tuple:
    return tuple(tuple(record[key]) if isinstance(record[key], list) else record[key] for key in IDENTITY_KEYS)


def _source_path(root: Path, name: str) -> Path:
    if not isinstance(name, str) or not name or Path(name).is_absolute() or ".." in Path(name).parts:
        raise QuoteGroupStyleError("分组样式源文件必须使用资料包内相对路径")
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise QuoteGroupStyleError("分组样式源文件不存在或越出资料包")
    return path


def _original_groups(path: Path) -> dict:
    """Recover nonempty physical-page line positions from the original PDF.

    Existing parser line_span is device-section-local. The extra page-line span
    prevents two same-named groups at the same local offset from being aliased.
    """
    import parse_att3_params as parser
    devices, _, _, _, rows = parser.parse_att3(path)
    positions, page_lines = {}, Counter()
    section, section_line = None, 0
    for page, raw in rows:
        page_lines[page] += 1
        line = re.sub(r"^(（[一二三四五六七八九十百零]+）)\1+", r"\1", raw)
        header = parser.HEADER_RE.match(line)
        if header:
            section = parser.cn_to_int(header.group(1))
            section_line = 0
            continue
        if section is not None:
            section_line += 1
            positions[(section, section_line)] = (page, page_lines[page])
    result = {}
    for device in devices:
        for parameter_index, parameter in enumerate(device["params"], 1):
            for group in parameter.get("group_path", []):
                first, last = group["line_span"]
                start = positions[(device["seq"], first)]
                end = positions[(device["seq"], last)]
                if start[0] != group["page"] or end[0] != group["page"]:
                    raise QuoteGroupStyleError("分组行号与原物理页不一致")
                record = result.setdefault(group["group_id"], {
                    "source_page_line_span": [start[1], end[1]], "members": {}})
                # first_child belongs to the parameter's membership, rather
                # than to a group's last repeated copy. Preserve each member
                # so a valid group cannot be moved to a different parameter.
                record["members"][(device["seq"], parameter_index)] = deepcopy(group)
    return result


def source_group_catalog(devices: list[dict], package_root: Path) -> list[dict]:
    """Validate prepared groups against the original file and return identities."""
    package_root = Path(package_root).resolve()
    cache, catalog = {}, {}
    checked_fields = ("group_kind", "label_raw", "number_raw", "number", "star", "page",
                      "line_span", "line_span_basis", "raw_text", "source_line_raw", "first_child")
    for device in devices:
        for parameter_index, parameter in enumerate(device.get("params", []), 1):
            if not parameter.get("group_path"):
                continue
            sources = parameter.get("sources") or device.get("sources") or []
            unique_sources = {(source.get("file"), source.get("source_sha256")) for source in sources}
            if len(unique_sources) != 1:
                raise QuoteGroupStyleError("分组来源必须唯一绑定原文件与SHA256")
            name, expected_sha = next(iter(unique_sources))
            path = _source_path(package_root, name)
            if name not in cache:
                actual_sha = _sha(path)
                if actual_sha != expected_sha:
                    raise QuoteGroupStyleError("分组原件SHA256已变化，请重新准备并确认样式")
                cache[name] = (actual_sha, _original_groups(path))
            actual_sha, original = cache[name]
            if actual_sha != expected_sha:
                raise QuoteGroupStyleError("同一源文件存在冲突SHA256")
            for group in parameter["group_path"]:
                original_record = original.get(group.get("group_id"))
                original_member = (original_record or {}).get("members", {}).get((int(device["seq"]), parameter_index))
                if not original_member or any(group.get(key) != original_member.get(key) for key in checked_fields):
                    raise QuoteGroupStyleError("当前分组身份与原PDF不符，请重新prepare")
                gid = group["group_id"]
                identity = {"source_file": name, "source_sha256": actual_sha,
                    "page": group["page"], "line_span": deepcopy(group["line_span"]),
                    "source_page_line_span": original_record["source_page_line_span"],
                    "line_span_basis": group["line_span_basis"], "label_raw": group["label_raw"],
                    "number_raw": group["number_raw"], "group_kind": group["group_kind"]}
                if gid in catalog and _identity(catalog[gid]) != _identity(identity):
                    raise QuoteGroupStyleError("分组标识重复且来源冲突")
                catalog[gid] = {**identity, "group_id": gid}
    return list(catalog.values())


class QuoteGroupStyles:
    def __init__(self, records: list[dict], catalog: list[dict], root: Path):
        self.root = Path(root).resolve()
        self.records = deepcopy(records)
        self.by_group, self.sources, self.used = {}, {}, set()
        catalog_by_identity = {}
        for entry in catalog:
            catalog_by_identity.setdefault(_identity(entry), []).append(entry)
        seen = set()
        allowed_keys = {*IDENTITY_KEYS, "mode"}
        for index, record in enumerate(self.records):
            if not isinstance(record, dict) or set(record) != allowed_keys:
                raise QuoteGroupStyleError("分组样式仅允许完整来源身份与mode，不能混入正文或答案")
            for key in ("line_span", "source_page_line_span"):
                span = record.get(key)
                if (not isinstance(span, list) or len(span) != 2 or
                    any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in span) or span[1] < span[0]):
                    raise QuoteGroupStyleError("分组样式行号范围无效")
            if record["mode"] not in MODES.get(record["group_kind"], set()):
                raise QuoteGroupStyleError("不支持的分组样式模式")
            if isinstance(record["page"], bool) or not isinstance(record["page"], int) or record["page"] < 1:
                raise QuoteGroupStyleError("分组样式页码无效")
            key = _identity(record)
            if key in seen:
                raise QuoteGroupStyleError("同一来源分组重复配置样式")
            seen.add(key)
            matches = catalog_by_identity.get(key, [])
            if len(matches) != 1:
                raise QuoteGroupStyleError("分组样式身份未唯一匹配当前原件（页码/行号/标签/SHA）")
            if record["number_raw"]:
                raise QuoteGroupStyleError("本项目样式只配置无编号外组，编号父项沿用原文")
            self.by_group[matches[0]["group_id"]] = (index, record["mode"])
            self.sources[record["source_file"]] = record["source_sha256"]

    def begin(self):
        self.used = set()
        for name, expected_sha in self.sources.items():
            if _sha(_source_path(self.root, name)) != expected_sha:
                raise QuoteGroupStyleError("分组原件SHA256已变化，拒绝套用旧样式")

    def mode_for(self, group: dict) -> str | None:
        value = self.by_group.get(group.get("group_id"))
        if value is None:
            return None
        index, mode = value
        record = self.records[index]
        if any(group.get(key) != record[key] for key in ("page", "line_span", "label_raw", "number_raw", "group_kind", "line_span_basis")):
            raise QuoteGroupStyleError("渲染时分组身份已变化")
        self.used.add(index)
        return mode

    def finish(self):
        if self.used != set(range(len(self.records))):
            raise QuoteGroupStyleError("分组样式含未消费的来源组，不能套用到其他资料")


def load_group_styles(path: Path | None, devices: list[dict], package_root: Path) -> QuoteGroupStyles | None:
    if path is None:
        return None
    path = Path(path)
    if not path.is_file():
        raise QuoteGroupStyleError(f"分组样式计划不存在：{path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) - {"schema_version", "purpose", "styles"} or not isinstance(data.get("styles"), list):
        raise QuoteGroupStyleError("分组样式须为styles清单，不能包含正文答案")
    return QuoteGroupStyles(data["styles"], source_group_catalog(devices, package_root), package_root)

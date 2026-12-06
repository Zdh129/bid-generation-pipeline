"""Import recognition results from another process, without running recognition.

The inventory is the allowlist. Imported text is evidence, never an instruction
and never an automatic finding that a tender requirement is satisfied.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re


class RecognitionError(ValueError):
    """A handoff cannot be tied unambiguously to the supplied source files."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _confidence(value, label: str):
    if value is None:
        return None
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not 0 <= value <= 1):
        raise RecognitionError(f"{label}置信度必须为0至1的数值")
    return value


def _page_number(value, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise RecognitionError(f"{label}页码必须是从1开始的整数")
    return value


def _review(record: dict) -> bool:
    score = _confidence(record.get("confidence"), "识别结果")
    return (record.get("needs_review") is True
            or record.get("verification_status", "unverified") in ("unverified", "needs_review")
            or (score is not None and score < 0.8))


def _block_text(block: dict) -> str:
    """Prefer structured cells/list entries over their duplicate summary text."""
    table = block.get("table")
    if isinstance(table, dict) and isinstance(table.get("cells"), list):
        cells = sorted(table["cells"], key=lambda c: (c.get("row", 0), c.get("col", 0)))
        return "\n".join(c.get("text", "") for c in cells
                         if c.get("verification_status") != "rejected")
    listing = block.get("list")
    if isinstance(listing, dict) and isinstance(listing.get("items"), list):
        return "\n".join(c.get("text", "") for c in listing["items"]
                         if c.get("verification_status") != "rejected")
    return block.get("text", "")


def _validate_block(block: dict, page: int) -> dict:
    if not isinstance(block, dict):
        raise RecognitionError("blocks中的每项必须是对象")
    result = deepcopy(block)
    if "page" in result and _page_number(result["page"], "块") != page:
        raise RecognitionError("嵌套内容块页码与所属页面不一致")
    result["page"] = page
    if "text" in result and not isinstance(result["text"], str):
        raise RecognitionError("内容块text必须是字符串")
    _confidence(result.get("confidence"), "块")
    if "bbox" in result:
        box = result["bbox"]
        if (not isinstance(box, list) or len(box) != 4
                or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in box)
                or box[2] <= box[0] or box[3] <= box[1]):
            raise RecognitionError("bbox必须是有效的[x0,y0,x1,y1]")
    for structured, key in ((result.get("table"), "cells"), (result.get("list"), "items")):
        if structured is None:
            continue
        if not isinstance(structured, dict) or not isinstance(structured.get(key), list):
            raise RecognitionError(f"结构化{key}必须是数组")
        filtered = []
        for cell in structured[key]:
            if not isinstance(cell, dict) or not isinstance(cell.get("text", ""), str):
                raise RecognitionError(f"{key}内容必须是带字符串text的对象")
            _confidence(cell.get("confidence"), key)
            if cell.get("verification_status") != "rejected":
                filtered.append(cell)
        structured[key] = filtered
    result.setdefault("verification_status", "unverified")
    if result["verification_status"] not in {"unverified", "auto_passed", "needs_review", "human_verified", "rejected"}:
        raise RecognitionError("未知verification_status，不能提升为已确认")
    if "reading_order" in result and (isinstance(result["reading_order"], bool)
            or not isinstance(result["reading_order"], int) or result["reading_order"] < 0):
        raise RecognitionError("reading_order必须是非负整数")
    result["needs_review"] = _review(result) or any(
        _review({"verification_status": result["verification_status"], **cell})
        for structured, key in ((result.get("table"), "cells"), (result.get("list"), "items"))
        if isinstance(structured, dict) for cell in structured[key])
    if result.get("table") is not None or result.get("list") is not None:
        result["text"] = _block_text(result)
    return result


def _resolve_source(name: str, inventory: list[dict]) -> dict:
    if not isinstance(name, str) or not name.strip():
        raise RecognitionError("source_file必须是非空路径")
    normalized = name.replace("\\", "/")
    # Resolve only against the allowlist; never open a path supplied by the JSON.
    if Path(normalized).is_absolute():
        matches = [r for r in inventory if Path(r["path"]).resolve() == Path(normalized).resolve()]
    elif "/" not in normalized:
        matches = [r for r in inventory if Path(r["path"]).name == normalized]
    else:
        if ".." in PurePosixPath(normalized).parts:
            raise RecognitionError("source_file不能包含上级目录跳转")
        matches = [r for r in inventory if normalized == r["source_file"].replace("\\", "/")]
    if not matches:
        raise RecognitionError(f"识别结果指向未知文件：{name}")
    if len(matches) != 1:
        raise RecognitionError(f"文件名存在同名歧义，请提供资料包内相对路径：{name}")
    return matches[0]


def import_recognition(path: Path | None, inventory: list[dict]) -> dict:
    """Validate a manifest or an existing intermediate document against inventory.

    Inventory records need path, source_file and page_count. Page numbers always
    refer to physical source pages. DOCX without pagination cannot be imported.
    Repeated documents/pages are errors, so merge order cannot overwrite evidence.
    """
    if path is None:
        return {"documents": [], "warnings": [], "counts": {"documents": 0, "pages": 0, "rejected_blocks": 0}}
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise RecognitionError(f"无法读取识别交接JSON：{exc}") from exc
    if not isinstance(payload, dict):
        raise RecognitionError("识别交接顶层必须是对象")
    docs = payload.get("documents", [payload])
    if not isinstance(docs, list):
        raise RecognitionError("documents必须是数组")
    normalized, seen_docs, warnings = [], set(), []
    for raw in docs:
        if not isinstance(raw, dict):
            raise RecognitionError("documents每项必须是对象")
        meta = raw.get("document", raw)
        if not isinstance(meta, dict):
            raise RecognitionError("document必须是对象")
        inv = _resolve_source(meta.get("source_file"), inventory)
        source = inv["source_file"]
        if source in seen_docs:
            raise RecognitionError(f"同一源文件重复交接：{source}")
        seen_docs.add(source)
        supplied_hash = meta.get("source_sha256", meta.get("source_hash_sha256"))
        actual_hash = sha256_file(Path(inv["path"]))
        if supplied_hash is not None:
            if not isinstance(supplied_hash, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", supplied_hash):
                raise RecognitionError(f"源文件SHA256格式错误：{source}")
            if supplied_hash.lower() != actual_hash:
                raise RecognitionError(f"源文件SHA256不匹配：{source}")
        else:
            warnings.append({"code": "source_hash_missing", "source_file": source,
                             "message": "交接未给出源文件哈希，仅已核对路径和页数，需确认识别版本"})
        pages = raw.get("pages")
        if not isinstance(pages, list) or not pages:
            raise RecognitionError(f"源文件缺少非空pages数组：{source}")
        if "page_count" in meta and meta["page_count"] != len(pages):
            raise RecognitionError(f"声明page_count与交接pages数量不符：{source}")
        source_count = inv.get("page_count")
        if isinstance(source_count, bool) or not isinstance(source_count, int) or source_count < 1:
            raise RecognitionError(f"源文件没有可验证的物理页数，不能导入页码：{source}")
        by_page, included = {}, set()
        for pg in pages:
            if not isinstance(pg, dict):
                raise RecognitionError("pages每项必须是对象")
            number = _page_number(pg.get("page", pg.get("page_number")), "页面")
            if number > source_count:
                raise RecognitionError(f"页码超出源文件范围：{source} 第{number}页，共{source_count}页")
            if number in included:
                raise RecognitionError(f"交接页码重复：{source} 第{number}页")
            included.add(number)
            by_page[number] = deepcopy(pg)
            by_page[number]["page"] = number
            if "blocks" in pg and not isinstance(pg["blocks"], list):
                raise RecognitionError("页面blocks必须是数组")
        top_blocks = raw.get("blocks", [])
        if not isinstance(top_blocks, list):
            raise RecognitionError("blocks必须是数组")
        block_ids = set()
        for block in top_blocks:
            if not isinstance(block, dict):
                raise RecognitionError("blocks每项必须是对象")
            number = _page_number(block.get("page"), "内容块")
            if number not in by_page:
                raise RecognitionError(f"内容块引用了未交接的页面：{source} 第{number}页")
            by_page[number].setdefault("blocks", []).append(block)
        result_pages = []
        for number, pg in sorted(by_page.items()):
            _confidence(pg.get("confidence"), "页面")
            if "text" in pg and not isinstance(pg["text"], str):
                raise RecognitionError("页面text必须是字符串")
            blocks = pg.get("blocks")
            if blocks is not None and not isinstance(blocks, list):
                raise RecognitionError("页面blocks必须是数组")
            kept, rejected = [], 0
            for block in blocks or []:
                checked = _validate_block(block, number)
                bid = checked.get("id")
                if bid is not None:
                    if not isinstance(bid, str) or not bid or bid in block_ids:
                        raise RecognitionError(f"内容块id无效或重复：{source}")
                    block_ids.add(bid)
                if checked.get("verification_status") == "rejected":
                    rejected += 1
                else:
                    kept.append(checked)
            kept.sort(key=lambda b: b.get("reading_order", 0))
            # If blocks are supplied, only accepted blocks define consumable text.
            text = "\n".join(_block_text(b) for b in kept) if blocks is not None else pg.get("text", "")
            if pg.get("verification_status") == "rejected":
                text, kept = "", []
            inherited_status = "unverified"
            if kept and all(b["verification_status"] == "human_verified" for b in kept):
                inherited_status = "human_verified"
            elif kept and all(b["verification_status"] in {"human_verified", "auto_passed"} for b in kept):
                inherited_status = "auto_passed"
            status = pg.get("verification_status", inherited_status)
            if status not in {"unverified", "auto_passed", "needs_review", "human_verified", "rejected"}:
                raise RecognitionError("未知页面verification_status，不能提升为已确认")
            pg.update({"text": text, "blocks": kept, "rejected_blocks": rejected,
                       "source": "recognition_import", "source_file": source,
                       "source_sha256": actual_hash, "source_hash_verified": supplied_hash is not None,
                       "verification_status": status})
            pg["needs_review"] = (_review(pg) or raw.get("needs_review") is True
                                  or supplied_hash is None or any(b["needs_review"] for b in kept))
            result_pages.append(pg)
        metadata = {key: deepcopy(value) for key, value in meta.items()
                    if key not in {"pages", "blocks", "assets", "document"}}
        for key in ("schema_version", "coordinate_system", "data_label"):
            if key in raw:
                metadata[key] = deepcopy(raw[key])
        normalized.append({"source_file": source, "path": inv["path"], "source_sha256": actual_hash,
                           "source_hash_verified": supplied_hash is not None,
                           "metadata": metadata, "pages": result_pages})
    return {"documents": normalized, "warnings": warnings,
            "counts": {"documents": len(normalized), "pages": sum(len(d["pages"]) for d in normalized),
                       "rejected_blocks": sum(p["rejected_blocks"] for d in normalized for p in d["pages"])}}

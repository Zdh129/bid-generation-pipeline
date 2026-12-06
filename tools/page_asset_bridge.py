"""Consume verified, complete page images from a local recognition handoff.

This bridge performs no recognition, rotation or image rewriting. The source
inventory is the allowlist; a provided but invalid replacement is an error,
never permission to silently render an older source image instead.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re

from PIL import Image

MIN_CONFIDENCE = 0.8
VERIFIED = {"auto_passed", "human_verified"}
RASTER_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif"}


class PageAssetError(ValueError):
    """A replacement page cannot be tied to a verified local source page."""


def _sha256(path: Path) -> str:
    try:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError as exc:
        raise PageAssetError("无法读取页面图或原始来源文件") from exc


def _hash(value, label: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", value):
        raise PageAssetError(f"{label}必须提供有效SHA256")
    return value.lower()


def _page(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise PageAssetError("页面图页码必须是从1开始的整数")
    return value


def _local_name(value, label: str, *, relative=False) -> str:
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise PageAssetError(f"{label}必须是非空本地路径")
    name = str(value).replace("\\", "/")
    if (re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", name) or name.startswith("//")
            or "\x00" in name):
        raise PageAssetError(f"{label}不能使用远程地址或URI")
    if relative and (PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts):
        raise PageAssetError(f"{label}必须是目录内相对路径，不能跨根")
    return PurePosixPath(name).as_posix() if relative else name


def _source_path(value) -> Path:
    path = Path(_local_name(value, "原始来源路径")).resolve()
    if not path.is_file():
        raise PageAssetError("页面图对应的原始来源文件不存在")
    return path


def _decode_image(path: Path) -> tuple[int, int, int]:
    try:
        with Image.open(path) as image:
            width, height = image.size
            frames = getattr(image, "n_frames", 1)
            if width <= 0 or height <= 0:
                raise PageAssetError("页面图尺寸必须为正数")
            image.verify()
        # verify() checks the container; load() also verifies pixel decoding.
        with Image.open(path) as image:
            image.load()
    except PageAssetError:
        raise
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise PageAssetError("页面图不是可完整解码的本地图像") from exc
    return width, height, frames


def _source_page_count(source: Path) -> int:
    if source.suffix.lower() == ".pdf":
        try:
            import pypdfium2 as pdfium
            with pdfium.PdfDocument(str(source)) as document:
                count = len(document)
        except Exception as exc:
            raise PageAssetError("无法核验原始PDF的物理页数") from exc
    elif source.suffix.lower() in RASTER_SUFFIXES:
        _, _, count = _decode_image(source)
    else:
        raise PageAssetError("页面图来源必须有可核验的PDF或栅格图像物理页码")
    return _page(count)


def _verification(record: dict, *, required=False) -> tuple[str | None, float | None]:
    status = record.get("verification_status")
    if (required or status is not None) and status not in VERIFIED:
        raise PageAssetError("页面图仅可使用auto_passed或human_verified结果")
    review = record.get("needs_review", False)
    if not isinstance(review, bool) or review:
        raise PageAssetError("待复核页面图不能用于输出")
    confidence = record.get("confidence")
    if confidence is not None:
        if (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
                or not math.isfinite(confidence) or not MIN_CONFIDENCE <= confidence <= 1):
            raise PageAssetError("页面图置信度不足0.8或格式不合法")
    return status, confidence


def _image_path(asset: dict, root: Path, *, index_record=False) -> Path:
    if not root.is_dir():
        raise PageAssetError("页面图交接目录不存在")
    if index_record:
        path = Path(_local_name(asset.get("image_path"), "页面图索引路径"))
        if not path.is_absolute():
            raise PageAssetError("页面图索引必须保存核验后的绝对路径")
    else:
        path = root / _local_name(asset.get("path"), "rendered_image.path", relative=True)
    path = path.resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise PageAssetError("页面图不存在或真实路径越过交接目录")
    return path


def _check_image(path: Path, expected_sha: str) -> tuple[int, int]:
    if _sha256(path) != expected_sha:
        raise PageAssetError("页面图SHA256不匹配，不能回退到原始渲染")
    width, height, frames = _decode_image(path)
    if frames != 1:
        raise PageAssetError("完整页面图必须是单帧图像")
    if _sha256(path) != expected_sha:
        raise PageAssetError("页面图在验证期间发生变化")
    return width, height


def validate_page_assets(handoff_path: Path, inventory: list[dict]) -> list[dict]:
    """Validate approved rendered_image entries; return JSON-serializable rows.

    Inventory rows provide source_file/path/source_sha256/page_count. Pages
    without rendered_image are left to the normal source-rendering path. A
    supplied replacement requires page-level approval, a mandatory image hash,
    full_page=True and an explicit boolean deskew_applied flag. No source bytes
    are changed. Additional metadata enables the loader to recheck boundaries.
    """
    manifest = Path(_local_name(handoff_path, "页面图交接JSON")).resolve()
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise PageAssetError("无法读取页面图交接JSON") from exc
    if not isinstance(payload, dict):
        raise PageAssetError("页面图交接顶层必须是对象")
    documents = payload.get("documents", [payload])
    if not isinstance(documents, list) or not isinstance(inventory, list):
        raise PageAssetError("documents和inventory必须为数组")
    allowed = {}
    for row in inventory:
        if not isinstance(row, dict):
            raise PageAssetError("库存每项必须是对象")
        name = _local_name(row.get("source_file"), "库存source_file", relative=True)
        if name in allowed:
            raise PageAssetError("库存存在重复source_file，页面图不能唯一对应")
        allowed[name] = row
    root = manifest.parent.resolve()
    results, seen_documents = [], set()
    for document in documents:
        if not isinstance(document, dict):
            raise PageAssetError("documents每项必须是对象")
        pages = document.get("pages", [])
        if not isinstance(pages, list) or any(not isinstance(p, dict) for p in pages):
            raise PageAssetError("页面图pages必须是对象数组")
        if not any("rendered_image" in p for p in pages):
            continue
        metadata = document.get("document", document)
        if not isinstance(metadata, dict):
            raise PageAssetError("页面图document元数据必须是对象")
        name = _local_name(metadata.get("source_file"), "source_file", relative=True)
        if name not in allowed or name in seen_documents:
            raise PageAssetError("页面图来源不在库存中或被重复交接")
        seen_documents.add(name)
        inv = allowed[name]
        source = _source_path(inv.get("path"))
        if PurePosixPath(name).name != source.name:
            raise PageAssetError("库存source_file与原始来源文件名不一致")
        expected_source = _hash(metadata.get("source_sha256"), "交接源文件SHA256")
        inventory_sha = _hash(inv.get("source_sha256"), "库存源文件SHA256")
        if expected_source != inventory_sha or _sha256(source) != expected_source:
            raise PageAssetError("页面图源文件SHA256与实际库存不一致")
        count = _page(inv.get("page_count"))
        if _source_page_count(source) != count:
            raise PageAssetError("库存页数与实际来源物理页数不一致")
        _verification(metadata)
        seen_pages = set()
        for page in pages:
            number = _page(page.get("page", page.get("page_number")))
            if number > count or number in seen_pages:
                raise PageAssetError("页面图页码超出来源范围或重复")
            seen_pages.add(number)
            if "rendered_image" not in page:
                continue
            image = page["rendered_image"]
            if not isinstance(image, dict):
                raise PageAssetError("rendered_image必须是对象")
            status, confidence = _verification(page, required=True)
            _, image_confidence = _verification(image)
            if image.get("full_page") is not True:
                raise PageAssetError("只允许full_page=true的完整页面图")
            if not isinstance(image.get("deskew_applied"), bool):
                raise PageAssetError("deskew_applied必须明确为布尔值")
            expected_image = _hash(image.get("sha256"), "页面图SHA256")
            path = _image_path(image, root)
            width, height = _check_image(path, expected_image)
            supplied_confidences = [c for c in (confidence, image_confidence) if c is not None]
            results.append({
                "source_file": name, "source_path": str(source), "source_sha256": expected_source,
                "page": number, "image_path": str(path), "image_sha256": expected_image,
                "deskew_applied": image["deskew_applied"], "full_page": True,
                "asset_root": str(root), "source_page_count": count,
                "verification_status": status, "needs_review": False,
                "confidence": min(supplied_confidences) if supplied_confidences else None,
                "width_px": width, "height_px": height,
            })
    return results


def load_page_asset(work_dir: Path, source_path: Path, page: int) -> Path | None:
    """Return a current verified replacement; no mapping returns None.

    The prepared index is {'assets': validated_rows}. Invalid, duplicate or
    stale mappings raise PageAssetError rather than falling back to source PDF.
    """
    number = _page(page)
    query = Path(_local_name(source_path, "查询来源路径")).resolve()
    index = Path(work_dir) / "page_assets.json"
    if not index.exists():
        return None
    try:
        payload = json.loads(index.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PageAssetError("无法读取页面图索引") from exc
    rows = payload.get("assets") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise PageAssetError("页面图索引必须包含assets数组")
    selected, seen = None, set()
    for row in rows:
        if not isinstance(row, dict):
            raise PageAssetError("页面图索引每项必须是对象")
        candidate = Path(_local_name(row.get("source_path"), "索引来源路径"))
        if not candidate.is_absolute():
            raise PageAssetError("页面图索引来源必须是绝对路径")
        candidate = candidate.resolve()
        candidate_page = _page(row.get("page"))
        key = (candidate, candidate_page)
        if key in seen:
            raise PageAssetError("页面图索引的来源及页码重复")
        seen.add(key)
        if candidate == query and candidate_page == number:
            selected = row
    if selected is None:
        return None
    source = _source_path(selected["source_path"])
    name = _local_name(selected.get("source_file"), "索引source_file", relative=True)
    if PurePosixPath(name).name != source.name:
        raise PageAssetError("页面图索引的来源文件名不匹配")
    if _sha256(source) != _hash(selected.get("source_sha256"), "索引源文件SHA256"):
        raise PageAssetError("页面图原始来源内容已变化，不能使用旧纠偏图")
    count = _page(selected.get("source_page_count"))
    if number > count or _source_page_count(source) != count:
        raise PageAssetError("页面图索引页码或来源物理页数不匹配")
    _verification(selected, required=True)
    if selected.get("full_page") is not True or not isinstance(selected.get("deskew_applied"), bool):
        raise PageAssetError("页面图索引缺少完整页或纠偏状态")
    root = Path(_local_name(selected.get("asset_root"), "交接目录")).resolve()
    image_path = _image_path(selected, root, index_record=True)
    _check_image(image_path, _hash(selected.get("image_sha256"), "索引页面图SHA256"))
    return image_path

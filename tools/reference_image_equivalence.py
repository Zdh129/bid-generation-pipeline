"""Evaluation-only exact, common-source image replay. Never generation input.

Two differently encoded images are accepted only when both can be reproduced
pixel-for-pixel from the same hash-bound source page and the same source extent.
No thumbnail, perceptual, size-only, caption or OCR comparison is used.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import io
import json
import math
from pathlib import Path
import re

from docx import Document
from docx.oxml.ns import qn
from PIL import Image, __version__ as PIL_VERSION

VERSION = "1.0.0"
RESAMPLE = {"nearest": Image.Resampling.NEAREST, "bilinear": Image.Resampling.BILINEAR,
            "bicubic": Image.Resampling.BICUBIC, "lanczos": Image.Resampling.LANCZOS}


class EquivalenceError(ValueError):
    pass


def _sha(blob):
    return hashlib.sha256(blob).hexdigest()


def _pixel(blob):
    with Image.open(io.BytesIO(blob)) as image:
        rgba = image.convert("RGBA")
        return _sha(str(rgba.size).encode() + rgba.tobytes())


def _style_boundary(node, styles):
    """Conservatively resolve paragraph/character defaults and basedOn chains."""
    if styles is None:
        return "缺少DOCX样式上下文，不能确认图像是否可见"
    hidden_tags = {qn("w:vanish"), qn("w:webHidden"), qn("w:specVanish")}
    defaults = styles.find(qn("w:docDefaults"))
    if defaults is not None and any(prop.tag in hidden_tags for prop in defaults.iter()):
        return "DOCX默认文字属性含隐藏设置"
    by_id = {}
    references = []
    for style in styles.findall(qn("w:style")):
        identity = style.get(qn("w:styleId"))
        by_id.setdefault(identity, []).append(style)
        if style.get(qn("w:type")) in {"paragraph", "character"} and style.get(qn("w:default")) in {"1", "true"}:
            references.append((style.get(qn("w:type")), identity))
    for ancestor in node.iterancestors():
        if ancestor.tag not in {qn("w:r"), qn("w:p")}:
            continue
        kind, properties_name, reference_name = (("character", "w:rPr", "w:rStyle") if ancestor.tag == qn("w:r")
                                                 else ("paragraph", "w:pPr", "w:pStyle"))
        properties = ancestor.find(qn(properties_name))
        if properties is None:
            continue
        reference_nodes = properties.findall(qn(reference_name))
        if len(reference_nodes) > 1:
            return "DOCX图像引用多重样式，显示状态不确定"
        references.extend((kind, ref.get(qn("w:val"))) for ref in reference_nodes)
    for kind, identity in references:
        seen = set()
        while identity is not None:
            if not identity or identity in seen or len(by_id.get(identity, [])) != 1:
                return "DOCX样式缺失/重复或继承循环，显示状态待核验"
            seen.add(identity)
            style = by_id[identity][0]
            if style.get(qn("w:type")) != kind:
                return "DOCX引用样式类型不确定"
            if any(prop.tag in hidden_tags for prop in style.iter()):
                return "DOCX图像继承样式含隐藏设置"
            parents = style.findall(qn("w:basedOn"))
            if len(parents) > 1:
                return "DOCX样式含多重继承，显示状态待核验"
            identity = parents[0].get(qn("w:val")) if parents else None
    return None


def _display_boundary(node, styles=None):
    """Refuse visible transforms not covered by the image replay contract."""
    if node.tag != qn("a:blip"):
        return "VML图像的可见变换尚未核验"
    parent = node
    while parent is not None and parent.tag != qn("w:drawing"):
        parent = parent.getparent()
    if parent is None or parent.find(qn("wp:inline")) is None or parent.find(qn("wp:anchor")) is not None:
        return "仅支持无浮动锚定的inline图像"
    if any(p.tag.endswith("}AlternateContent") for p in parent.iterancestors()):
        return "图像含可选显示分支"
    style_reason = _style_boundary(parent, styles)
    if style_reason:
        return style_reason
    for ancestor in parent.iterancestors():
        hidden = any(prop.tag in {qn("w:vanish"), qn("w:webHidden"), qn("w:specVanish")}
                     for properties in ancestor if properties.tag == qn("w:rPr") for prop in properties)
        if ancestor.tag == qn("w:del") or hidden:
            return "DOCX图像含隐藏或删除显示属性"
    for child in parent.iter():
        local = child.tag.rsplit("}", 1)[-1]
        if local == "srcRect" and any(str(v) not in {"0", "0.0"} for v in child.attrib.values()):
            return "DOCX显示裁剪未纳入共同区域"
        if local == "xfrm" and (str(child.get("rot", "0")) != "0" or
                                  child.get("flipH", "0") not in {"0", "false"} or child.get("flipV", "0") not in {"0", "false"}):
            return "DOCX另有显示旋转或镜像"
        if local in {"tile", "custGeom"} or local == "prstGeom" and child.get("prst") != "rect":
            return "DOCX显示形状/平铺未核验"
        if local in {"scene3d", "sp3d", "effectDag"} or local == "effectLst" and len(child):
            return "DOCX图像含未核验的三维或视觉效果"
        if local == "fillRect" and any(str(v) not in {"0", "0.0"} for v in child.attrib.values()):
            return "DOCX另有非默认填充裁剪"
    if any(child.tag != qn("a:extLst") for child in node):
        return "DOCX图像具有未核验的颜色或透明度效果"
    for extension in node.iterdescendants():
        if extension.tag.rsplit("}", 1)[-1] not in {"extLst", "ext", "useLocalDpi"}:
            return "DOCX图像扩展具有未核验显示效果"
    return None


def _images(path, *, snapshot=None):
    doc = Document(io.BytesIO(snapshot if snapshot is not None else Path(path).read_bytes()))
    result = []
    for node in doc.element.body.iter():
        rid = node.get(qn("r:embed")) if node.tag == qn("a:blip") else node.get(qn("r:id")) if node.tag.endswith("}imagedata") else None
        if not rid:
            continue
        relation = doc.part.rels.get(rid)
        if relation is None or relation.is_external:
            raise EquivalenceError("外链或缺失图像不能自动核验")
        blob = relation.target_part.blob
        with Image.open(io.BytesIO(blob)) as image:
            image.load()
            result.append({"index": len(result), "location": f"image[{len(result)}]", "asset_sha256": _sha(blob),
                           "pixel_sha256": _pixel(blob), "size": list(image.size), "format": image.format,
                           "display_pending_reason": _display_boundary(node, doc.styles.element), "_blob": blob})
    return result


def inspect_docx_images(path):
    """Metadata only, in actual embedded occurrence order (duplicates retained)."""
    return [{key: value for key, value in row.items() if key != "_blob"} for row in _images(path)]


def _integer(value, lo, hi):
    return isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi


def _region(region, width, height):
    if region is None:
        return None
    if (not isinstance(region, list) or len(region) != 4
            or any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in region)
            or not 0 <= region[0] < region[2] <= width or not 0 <= region[1] < region[3] <= height):
        raise EquivalenceError("共同source_region超出原页或格式无效")
    return region


def _encode_image(image, encode):
    if not isinstance(encode, dict):
        raise EquivalenceError("编码参数格式无效")
    output = io.BytesIO()
    if encode == {"format": "PNG"}:
        image.save(output, "PNG")
    elif (set(encode) == {"format", "quality", "subsampling", "optimize", "progressive"}
          and encode["format"] == "JPEG" and _integer(encode["quality"], 1, 100)
          and _integer(encode["subsampling"], 0, 2) and isinstance(encode["optimize"], bool) and isinstance(encode["progressive"], bool)):
        image.save(output, "JPEG", **{key: value for key, value in encode.items() if key != "format"})
    else:
        raise EquivalenceError("编码必须为PNG或完整明确的JPEG参数")
    return output.getvalue()


def _deskew_expanded(image, spec, source_region):
    """Replay a bounded, full-source small rotation without trimming content."""
    required = {"angle_degrees", "resample", "expand", "fill_rgb"}
    if not isinstance(spec, dict) or set(spec) != required:
        raise EquivalenceError("纠偏需完整明确的角度/采样/扩展/白底参数")
    angle = spec["angle_degrees"]
    if (isinstance(angle, bool) or not isinstance(angle, (int, float))
            or not math.isfinite(angle) or abs(angle) > 4.75
            or abs(angle / 0.05 - round(angle / 0.05)) > 1e-8):
        raise EquivalenceError("纠偏角仅允许有限±4.75度内的0.05度步进")
    if (spec["resample"] != "BICUBIC" or spec["expand"] is not True
            or spec["fill_rgb"] != [255, 255, 255]):
        raise EquivalenceError("纠偏只能BICUBIC、expand=True并填充RGB白底")
    if source_region is not None:
        raise EquivalenceError("纠偏证明仅允许完整共同原页，不能结合裁区")
    return image.rotate(float(angle), resample=Image.Resampling.BICUBIC,
                        expand=True, fillcolor=(255, 255, 255))


def _fullpage_crop_contract(transform, source, source_region, render_rotation):
    if (source.suffix.lower() != '.pdf' or transform['backend'] != 'pymupdf'
            or source_region is None or render_rotation != 0 or 'deskew' in transform
            or transform.get('render_region_mode') != 'fullpage_then_crop'):
        raise EquivalenceError('整页裁图须同一PDF原区、零旋转且不可结合纠偏')
    # An explicitly selected full-page crop can use its raw RGB page raster.
    # Invalid present specs must not be treated as an omitted lossless stage.
    if 'pre_crop_encode' not in transform:
        return
    spec = transform['pre_crop_encode']
    if (not isinstance(spec, dict)
            or set(spec) != {'format', 'quality', 'subsampling', 'optimize', 'progressive'}
            or spec.get('format') != 'JPEG' or not _integer(spec.get('quality'), 92, 92)
            or not _integer(spec.get('subsampling'), 2, 2)
            or spec.get('optimize') is not True or spec.get('progressive') is not False):
        raise EquivalenceError('整页裁图须同一PDF原区、零旋转及完整JPEG92前置编码')


def _aligned_crop(region, scale, width, height):
    scaled = [value * scale for value in region]
    if any(abs(value - round(value)) > 1e-6 for value in scaled):
        raise EquivalenceError('共同原页裁区未严格对齐整页渲染整数像素网格')
    bounds = [round(value) for value in scaled]
    _region(bounds, width, height)
    return bounds


def replay_transform(source, page, transform, *, source_region=None):
    """Replay a data-only allowlisted pipeline, returning encoded bytes.

    source_region is shared by both sides of a proof. PDF coordinates are
    unrotated physical-page points; native-image coordinates are source pixels.
    """
    source = Path(source)
    if not _integer(page, 1, 100000):
        raise EquivalenceError("source_page必须从1开始")
    allowed = {"backend", "dpi", "render_max_dimension", "render_rotate", "intermediate_encode", "rotate", "resize", "encode", "deskew", "render_region_mode", "pre_crop_encode"}
    if not isinstance(transform, dict) or set(transform) - allowed or "backend" not in transform or "encode" not in transform:
        raise EquivalenceError("变换只允许明确渲染/旋转/缩放/编码参数")
    backend = transform["backend"]
    render_rotation = transform.get("render_rotate", 0)
    if not isinstance(render_rotation, int) or isinstance(render_rotation, bool) or render_rotation not in (0, 90, 180, 270):
        raise EquivalenceError("渲染矩阵只允许明确整数直角旋转")
    fullpage_crop = ('render_region_mode' in transform or 'pre_crop_encode' in transform)
    if fullpage_crop:
        _fullpage_crop_contract(transform, source, source_region, render_rotation)
    if source.suffix.lower() == ".pdf":
        dpi = transform.get("dpi")
        if not _integer(dpi, 36, 600):
            raise EquivalenceError("PDF变换必须明确36至600的整数DPI")
        maximum = transform.get("render_max_dimension")
        if "render_max_dimension" in transform and not _integer(maximum, 1, 10000):
            raise EquivalenceError("渲染尺寸上限必须是明确正整数")
        if backend == "pymupdf":
            import pymupdf
            with pymupdf.open(source) as pdf:
                if page > len(pdf):
                    raise EquivalenceError("原PDF物理页越界")
                original = pdf[page - 1]
                if original.rotation and source_region is not None:
                    raise EquivalenceError("带原生旋转的PDF裁边需明确页坐标适配，当前保留待核验")
                region = _region(source_region, original.rect.width, original.rect.height)
                clip = pymupdf.Rect(*region) if region and not fullpage_crop else None
                scale = min(dpi / 72, maximum / max(original.rect.width, original.rect.height)) if maximum else dpi / 72
                if fullpage_crop and math.ceil(original.rect.width * scale) * math.ceil(original.rect.height * scale) > 80_000_000:
                    raise EquivalenceError('整页裁图渲染大小越界')
                matrix = pymupdf.Matrix(scale, scale).prerotate(render_rotation)
                pix = original.get_pixmap(matrix=matrix, clip=clip, colorspace=pymupdf.csRGB, alpha=False)
                image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                if fullpage_crop:
                    bounds = _aligned_crop(region, scale, image.width, image.height)
                    if 'pre_crop_encode' in transform:
                        encoded = _encode_image(image, transform['pre_crop_encode'])
                        with Image.open(io.BytesIO(encoded)) as decoded:
                            image = decoded.convert('RGB')
                    image = image.crop(bounds)
        elif backend == "pdfium":
            if source_region is not None:
                raise EquivalenceError("pdfium裁边坐标尚未验证，保留待核验")
            import pypdfium2
            pdf = pypdfium2.PdfDocument(str(source))
            try:
                if page > len(pdf):
                    raise EquivalenceError("原PDF物理页越界")
                original = pdf[page - 1]
                scale = min(dpi / 72, maximum / max(original.get_size())) if maximum else dpi / 72
                bitmap = original.render(scale=scale, rotation=render_rotation)
                try:
                    image = bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
            finally:
                pdf.close()
        else:
            raise EquivalenceError("PDF只允许固定pymupdf或pdfium渲染")
    else:
        if backend != "native_image" or page != 1 or "dpi" in transform or "render_rotate" in transform or "render_max_dimension" in transform:
            raise EquivalenceError("原图只允许native_image和第1页")
        with Image.open(source) as original:
            if getattr(original, "n_frames", 1) != 1:
                raise EquivalenceError("多帧原图需独立帧基准")
            image = original.convert("RGB")
        region = _region(source_region, image.width, image.height)
        if region:
            if any(not _integer(n, 0, max(image.size)) for n in region):
                raise EquivalenceError("原图裁边必须使用明确整数像素")
            image = image.crop(region)
    if image.width * image.height > 80_000_000:
        raise EquivalenceError("单图过大，需单独核验")
    if "deskew" in transform:
        # The source-preserving external page asset is corrected before the
        # generator's raw JPEG82 cache and final JPEG62 embedding stages.
        image = _deskew_expanded(image, transform["deskew"], source_region)
        if image.width * image.height > 80_000_000:
            raise EquivalenceError("扩展纠偏后单图过大，需单独核验")
    if "intermediate_encode" in transform:
        # The existing generator encodes its raw PDF cache as JPEG82, then
        # decodes it before fit/embedding as JPEG62. Preserve that explicit
        # lossy stage rather than treating two encodings as interchangeable.
        intermediate = _encode_image(image, transform["intermediate_encode"])
        with Image.open(io.BytesIO(intermediate)) as decoded:
            image = decoded.convert("RGB")
    rotation = transform.get("rotate", 0)
    if not isinstance(rotation, int) or rotation not in (0, 90, 180, 270) or isinstance(rotation, bool):
        raise EquivalenceError("只允许明确直角旋转")
    if rotation:
        image = image.transpose({90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_270}[rotation])
    resize = transform.get("resize")
    if resize is not None:
        if (not isinstance(resize, dict) or set(resize) != {"width", "height", "resample"}
                or not all(_integer(resize.get(k), 1, 10000) for k in ("width", "height"))
                or resize.get("resample") not in RESAMPLE):
            raise EquivalenceError("缩放需明确整数宽高和白名单采样器")
        image = image.resize((resize["width"], resize["height"]), RESAMPLE[resize["resample"]])
    return _encode_image(image, transform["encode"])


def verify_equivalences(reference_docx, candidate_docx, proofs, *, package_root):
    """Recompute proofs; return a reference-occurrence-denominated audit report.

    Empty proofs deliberately yield all pending. This function never searches
    perceptual candidates, accepts saved match booleans or infers approval.
    """
    reference_docx, candidate_docx = Path(reference_docx), Path(candidate_docx)
    root = Path(package_root).resolve()
    ref_bytes, cand_bytes = reference_docx.read_bytes(), candidate_docx.read_bytes()
    reference, candidate = _images(reference_docx, snapshot=ref_bytes), _images(candidate_docx, snapshot=cand_bytes)
    ref_sha, cand_sha = _sha(ref_bytes), _sha(cand_bytes)
    if isinstance(proofs, (str, Path)):
        proofs = json.loads(Path(proofs).read_text(encoding="utf-8"))
    if isinstance(proofs, dict):
        if set(proofs) != {"schema_version", "reference_docx_sha256", "candidate_docx_sha256", "proofs"} or proofs.get("schema_version") != VERSION:
            raise EquivalenceError("等价证明清单版本/字段不合法")
        if proofs["reference_docx_sha256"] != ref_sha or proofs["candidate_docx_sha256"] != cand_sha:
            raise EquivalenceError("等价证明绑定的DOCX SHA已变化")
        proofs = proofs["proofs"]
    if not isinstance(proofs, list) or any(not isinstance(p, dict) for p in proofs):
        raise EquivalenceError("proofs必须是数据对象列表")
    required = {"reference_index", "reference_asset_sha256", "candidate_index", "candidate_asset_sha256", "source_file", "source_sha256", "source_page", "source_region", "reference_transform", "candidate_transform"}
    ref_counts = Counter(p.get("reference_index") for p in proofs if isinstance(p.get("reference_index"), int))
    cand_counts = Counter(p.get("candidate_index") for p in proofs if isinstance(p.get("candidate_index"), int))
    by_ref, invalid = {}, []
    for proof in proofs:
        ri, ci = proof.get("reference_index"), proof.get("candidate_index")
        if not _integer(ri, 0, len(reference) - 1):
            invalid.append({"reason": "未知reference occurrence", "proof": proof}); continue
        row = {"status": "pending", "reference_index": ri, "candidate_index": ci, "reason": None}
        by_ref.setdefault(ri, []).append(row)
        try:
            if set(proof) != required:
                raise EquivalenceError("证明字段必须完整且不能包含自报match或任意脚本")
            if not _integer(ci, 0, len(candidate) - 1) or ref_counts[ri] != 1 or cand_counts[ci] != 1:
                raise EquivalenceError("图像必须逐次一一对应，不能重复消费候选图")
            if reference[ri]["display_pending_reason"] or candidate[ci]["display_pending_reason"]:
                raise EquivalenceError(reference[ri]["display_pending_reason"] or candidate[ci]["display_pending_reason"])
            if (proof["reference_asset_sha256"] != reference[ri]["asset_sha256"]
                    or proof["candidate_asset_sha256"] != candidate[ci]["asset_sha256"]):
                raise EquivalenceError("DOCX实际嵌图SHA与证明不一致")
            name = proof["source_file"]
            if not isinstance(name, str) or not name or Path(name).is_absolute() or ".." in Path(name).parts:
                raise EquivalenceError("原件需资料包根相对路径")
            path = (root / name).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise EquivalenceError("原件不存在或越出资料包")
            if not re.fullmatch(r"[a-f0-9]{64}", str(proof["source_sha256"])) or _sha(path.read_bytes()) != proof["source_sha256"]:
                raise EquivalenceError("原件SHA已变化或未绑定")
            replay = {}
            for side, observed in (("reference", reference[ri]), ("candidate", candidate[ci])):
                blob = replay_transform(path, proof["source_page"], proof[f"{side}_transform"], source_region=proof["source_region"])
                digest = _pixel(blob)
                if digest != observed["pixel_sha256"]:
                    raise EquivalenceError(f"{side}确定变换未复现完整像素")
                replay[side] = {"asset_sha256": observed["asset_sha256"], "pixel_sha256": observed["pixel_sha256"],
                                "replayed_asset_sha256": _sha(blob), "replayed_pixel_sha256": digest, "transform": proof[f"{side}_transform"]}
            if _sha(path.read_bytes()) != proof["source_sha256"]:
                raise EquivalenceError("重放期间原件内容发生变化")
            row.update(status="match", reason="同一原件物理页/共同区域，两侧确定变换均逐像素复现",
                       source_file=name, source_sha256=proof["source_sha256"], source_page=proof["source_page"],
                       source_region=proof["source_region"], replay=replay)
        except Exception as exc:
            row["reason"] = f"{type(exc).__name__}: {exc}"
    rows = []
    for image in reference:
        proposals = by_ref.get(image["index"], [])
        rows.append({"reference_index": image["index"], "reference_asset_sha256": image["asset_sha256"],
                     "reference_pixel_sha256": image["pixel_sha256"], "status": proposals[0]["status"] if len(proposals) == 1 else "pending",
                     "proof": proposals[0] if len(proposals) == 1 else None,
                     "reason": "未提供可重现的严格变换" if not proposals else "重复证明不允许" if len(proposals) != 1 else proposals[0]["reason"]})
    import pymupdf
    if _sha(reference_docx.read_bytes()) != ref_sha or _sha(candidate_docx.read_bytes()) != cand_sha:
        raise EquivalenceError("核验期间DOCX内容发生变化")
    return {"schema_version": VERSION, "method": "exact_common_source_dual_replay", "reference_docx_sha256": ref_sha,
            "candidate_docx_sha256": cand_sha, "reference_image_count": len(reference), "candidate_image_count": len(candidate),
            "verified_equivalences": sum(r["status"] == "match" for r in rows), "pending_equivalences": sum(r["status"] != "match" for r in rows),
            "images": rows, "invalid_proofs": invalid, "runtime": {"pymupdf": pymupdf.version[0], "mupdf": pymupdf.version[1], "pillow": PIL_VERSION},
            "limitations": ["此核验仅证明图像的共同来源和确定变换；不批准投标响应、源页审核或正式生成。", "未提供证明、渲染版本不同或未精确复现的图片均保留pending；不使用感知相似度或尺寸相等。"]}

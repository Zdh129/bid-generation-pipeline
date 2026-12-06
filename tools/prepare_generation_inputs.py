"""Prepare generation inputs from original files and an optional recognition handoff.

No OCR, model loading, network calls or V8/reference-answer extraction occurs here.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re
import tempfile
import types
import zipfile
from xml.etree import ElementTree

from recognition_bridge import RecognitionError, import_recognition, sha256_file

TEXT_THRESHOLD = 40
RASTER = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
SUPPORTED = {".pdf", ".docx", ".xls", ".xlsx", *RASTER}
PENDING = "【待确认】"


def _under(path: Path, root: Path | None) -> bool:
    return bool(root and (path == root or root in path.parents))


def _seq(path: Path) -> int | None:
    # The device directory owns the association; a misleading file name must
    # not move its evidence into another equipment group.
    for part in reversed(path.parent.parts):
        match = re.search(r"(?:包\d+|B\d+|EX|pkg|ex|示例)-0*(\d+)(?:#|\s|$)", part, re.I)
        if match:
            return int(match.group(1))
    return None


def _kind(path: Path) -> str:
    for regex, kind in ((r"确认|偏离", "confirm"), (r"彩页|说明书|白皮书|产品介绍", "brochure"),
                        (r"承诺", "commitment"), (r"检测报告|校准|证书", "report"), (r"方案", "scheme")):
        if re.search(regex, path.name):
            return kind
    return "other"


def _role(path: Path, paths: dict) -> str:
    name = path.name
    if path == paths.get("v8") or re.search(r"(?:^|_)V\d+_", name, re.I):
        return "reference_excluded"
    if "提示词" in name or "精修和废标项分析" in name:
        return "prompt_excluded"
    if _under(path, paths.get("template_dir")):
        return "template_excluded"
    if any("设备信息" in part for part in path.parts) or _seq(path) is not None:
        return "device_attachment"
    if any("投标主体" in part for part in path.parts):
        return "bidder_attachment"
    if _under(path, paths.get("tender_dir")) or any("招标文件" in part for part in path.parts):
        return "official_tender"
    return "other"


def _native_pages(path: Path, role: str) -> tuple[int | None, list[dict]]:
    if role.endswith("_excluded"):
        return None, []
    ext = path.suffix.lower()
    if ext == ".pdf":
        import pymupdf
        with pymupdf.open(path) as document:
            pages = [{"page": n + 1, "text": pg.get_text("text").replace("\u00a0", " "),
                      "width": pg.rect.width, "height": pg.rect.height,
                      "has_raster_images": bool(pg.get_images()), "page_basis": "physical_page"}
                     for n, pg in enumerate(document)]
            if role=='device_attachment' and _kind(path)=='confirm':
                from native_table_fields import explicit_product_fields
                for pg,record in zip(document,pages):
                    record['explicit_product_fields']=explicit_product_fields(pg,kind='confirm')
            return len(pages), pages
    if ext in RASTER:
        return 1, [{"page": 1, "text": "", "has_raster_images": True, "page_basis": "image"}]
    if ext == ".docx":
        with zipfile.ZipFile(path) as archive:
            document = ElementTree.fromstring(archive.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        text = "\n".join("".join(t.text or "" for t in p.findall(".//w:t", ns))
                         for p in document.findall(".//w:p", ns))
        return None, [{"page": 1, "text": text, "page_basis": "document_text_no_pagination"}]
    return None, []


def _find_annex(paths: dict, inventory: list[dict]) -> Path:
    for key in ("annex3", "annex3_pdf", "parameters_pdf", "params_pdf"):
        if key in paths:
            candidate = Path(paths[key])
            if not any(Path(r["path"]) == candidate for r in inventory):
                raise ValueError("配置的技术参数PDF不在资料库存中")
            return candidate
    matches = [Path(r["path"]) for r in inventory if r["role"] == "official_tender"
               and Path(r["path"]).suffix.lower() == ".pdf"
               and re.search(r"附件\s*3|annex3|采购参数", Path(r["path"]).name, re.I)]
    preferred = [p for p in matches if _under(p, paths.get("tender_dir"))]
    matches = preferred or matches
    if len(matches) != 1:
        raise ValueError("无法唯一确定技术参数PDF，请在paths设置annex3_pdf")
    return matches[0]


def _brand_model(seq: int, corpus: list[dict]) -> dict:
    candidates = {"brand": {}, "model": {}}
    label_start = r"^[ \t]*(?:\d+\s*[、.．]\s*)?"
    patterns = {
        "brand": re.compile(label_start + r"(?:设备品牌|产品品牌|品牌|生产厂家|制造商|生产商)\s*[:：]\s*([^\n:：]{2,45})", re.M),
        "model": re.compile(label_start + r"(?:投标型号|规格型号|产品型号|设备型号|型号)\s*[:：]\s*([A-Za-z0-9][A-Za-z0-9\-/\. ]{1,35})", re.M),
    }
    brand_origin=re.compile(label_start+r'(?:设备品牌|产品品牌|品牌)\s*/\s*(?:原产地|产地)\s*[:：]\s*([^\n/:：]{2,45})\s*/\s*([^\n/:：]{1,30})\s*$',re.M)

    def add(field: str, value: str, source: dict):
        value = value.strip(" \t;；,，。")
        if not value or re.fullmatch(r"[\d\s.]+", value):
            return
        # Model punctuation can distinguish actual products (X1.2 vs X12).
        # Collapse only whitespace/case; do not invent an equivalence key.
        key = re.sub(r"\s+", "", value).upper()
        item = candidates[field].setdefault(key, {"value": value, "status": "candidate",
                                                 "needs_review": True, "sources": []})
        if source not in item["sources"]:
            item["sources"].append(source)

    records = [r for r in corpus if r["seq"] == seq]
    for rec in records:
        # File naming is a lead, never a second independent confirmation.
        for match in re.finditer(r"[A-Za-z][A-Za-z0-9]*[-/]?[A-Za-z0-9\-/]*\d[A-Za-z0-9\-/]*", Path(rec["file"]).stem):
            token = match.group(0).strip("-/")
            if len(token) >= 3 and not re.fullmatch(r"(?:B?\d+)-\d+", token, re.I):
                add("model", token, {"file": rec["source_file"], "page": None, "how": "filename",
                                     "source_sha256": rec["source_sha256"]})
        for page in rec["page_texts"]:
            for match in brand_origin.finditer(page['text']):
                value=match.group(1).strip()
                add('brand',value,{'file':rec['source_file'],'page':page['page'],
                    'how':page['source'],'source_sha256':rec['source_sha256'],
                    'verification_status':page.get('verification_status','unverified'),
                    'confidence':page.get('confidence'),'needs_review':page['needs_review'],
                    'labelled_text':match.group(0),'labelled_value':value,'kind':rec['kind'],
                    'field_mapping':'explicit_brand_origin_pair','origin_value':match.group(2).strip()})
            for table in page.get('explicit_product_fields',[]) if rec['kind']=='confirm' else []:
                for field,cell in table['fields'].items():
                    add(field,cell['value'],{'file':rec['source_file'],'page':page['page'],
                        'how':'native_pdf_table_cell','source_sha256':rec['source_sha256'],
                        'verification_status':page.get('verification_status','unverified'),
                        'confidence':page.get('confidence'),'needs_review':page['needs_review'],
                        'labelled_text':cell['header_text']+'：'+cell['value'],
                        'labelled_value':cell['value'],'kind':rec['kind'],
                        'table_evidence':table,'field_cell':cell})
            for field, regex in patterns.items():
                for match in regex.finditer(page["text"]):
                    add(field, match.group(1), {"file": rec["source_file"], "page": page["page"],
                        "how": page["source"], "source_sha256": rec["source_sha256"],
                        "verification_status": page.get("verification_status", "unverified"),
                        "confidence": page.get("confidence"), "needs_review": page["needs_review"],
                        "labelled_text": match.group(0), "labelled_value":match.group(1).strip(" \t;；,，。"), "kind": rec["kind"]})
    values, reasons = {}, {}
    for field in ("brand", "model"):
        # Filename tokens are discovery leads. Only an unambiguous, explicit
        # label on a verified source page can supply a value. A low-quality
        # or conflicting labelled alternative keeps the entire field pending.
        labelled = [v for v in candidates[field].values()
                    if any(s.get("page") and s.get("labelled_text") for s in v["sources"])]
        verified = lambda s: (s.get("page") and s.get("labelled_text")
            and s.get("needs_review") is False
            and s.get("verification_status") in {"auto_passed", "human_verified"}
            and (s.get("confidence") is None or isinstance(s["confidence"], (int, float))
                 and not isinstance(s["confidence"], bool) and s["confidence"] >= .8))
        if len(labelled) == 1 and any(verified(s) for s in labelled[0]["sources"]):
            item = labelled[0]
            item.update(status="source_verified", needs_review=False)
            # A normalized filename key may merge with the label. The exact
            # accepted label supplies the value, never the first filename.
            item['value'] = next(s['labelled_value'] for s in item['sources'] if verified(s))
            values[field] = item["value"]
            reasons[field] = "已核验来源页中唯一的显式标签；原文、SHA256和物理页均保留"
        else:
            values[field] = PENDING
            reasons[field] = ("来源页存在多个品牌/型号候选，需确认投标选型" if len(labelled) > 1 else
                             "来源页标签尚未通过复核" if labelled else "仅文件名候选或缺少显式来源页标签，待确认")
    return {"seq": seq, **values,
            "brand_reason": reasons["brand"], "model_reason": reasons["model"],
            "brand_candidates": list(candidates["brand"].values()),
            "model_candidates": list(candidates["model"].values()),
            "sources": [{"file": r["source_file"], "source_sha256": r["source_sha256"],
                         "pages": [{"page": p["page"], "state": p["state"], "needs_review": p["needs_review"]}
                                   for p in r["page_texts"]]} for r in records],
            "files": [r["source_file"] for r in records], "reference_answer_used": False}


def prepare(paths: dict, project: dict, work_dir: Path, recognition_path: Path | None = None) -> dict:
    """Write complete, explicit pending inputs; do not invent unreadable evidence."""
    work_dir = Path(work_dir).resolve()
    config = {k: Path(v).expanduser().resolve() for k, v in paths.items()
              if isinstance(v, (str, Path)) and not k.startswith("$")}
    root = config.get("package_root")
    if root is None or not root.is_dir():
        raise ValueError("paths.package_root必须指向存在的原始资料包目录")
    inventory, warnings = [], []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name.startswith(".") or path.suffix.lower() not in SUPPORTED:
            continue
        if path.is_symlink() or not _under(path.resolve(), root):
            warnings.append({"code": "source_link_skipped", "file": str(path.relative_to(root))})
            continue
        role = _role(path, config)
        record = {"source_file": path.relative_to(root).as_posix(), "path": str(path), "role": role,
                  "seq": _seq(path) if role == "device_attachment" else None,
                  "kind": _kind(path), "bytes": path.stat().st_size, "source_sha256": sha256_file(path)}
        try:
            record["page_count"], record["pages"] = _native_pages(path, role)
        except Exception as exc:
            record.update({"page_count": None, "pages": [], "error": f"{type(exc).__name__}: {exc}"})
            warnings.append({"code": "native_extract_failed", "file": record["source_file"], "message": record["error"]})
        inventory.append(record)
    # Validate the entire handoff before writing any generated input files.
    imported = import_recognition(recognition_path, inventory)
    warnings.extend(imported["warnings"])
    imported_map = {r["source_file"]: {p["page"]: p for p in r["pages"]} for r in imported["documents"]}
    corpus, status_documents = [], []
    attachment_pairs = []
    for record in inventory:
        merged_pages = []
        source = record["source_file"]
        if record["role"].endswith("_excluded") and source in imported_map:
            raise RecognitionError(f"对照稿、模板或提示词不允许作为设备证据导入：{source}")
        for native in record["pages"]:
            page = deepcopy(native)
            imported_page = imported_map.get(source, {}).get(page["page"])
            if imported_page is not None:
                page.update(deepcopy(imported_page))
                state = "recognition_imported" if page["text"].strip() else "pending_recognition"
                page["source"] = "recognition_import"
            else:
                page["source"] = "text_layer"
                count = len(re.sub(r"\s+", "", page["text"]))
                state = "text_layer" if count >= TEXT_THRESHOLD else "pending_recognition"
                page["needs_review"] = state == "pending_recognition"
                page["verification_status"] = "auto_passed" if state == "text_layer" else "unverified"
            page["state"] = state
            page["chars"] = len(re.sub(r"\s+", "", page["text"]))
            page["source_file"] = source
            page["source_sha256"] = record["source_sha256"]
            merged_pages.append(page)
        record["pages"] = merged_pages
        status_documents.append({k: record[k] for k in ("source_file", "path", "role", "seq", "kind", "page_count", "source_sha256")}
                                | {"pages": [{k: p.get(k) for k in ("page", "state", "source", "chars", "needs_review", "verification_status", "confidence", "source_hash_verified", "page_basis")}
                                             for p in merged_pages], "error": record.get("error")})
        if record["role"] in {"device_attachment", "bidder_attachment"} and _under(Path(record["path"]), config.get("attachments_dir")):
            attachment_pairs.append([Path(record["path"]).relative_to(config["attachments_dir"]).as_posix(), record["page_count"]])
        if record["role"] != "device_attachment":
            continue
        seq = record["seq"]
        if seq is None:
            warnings.append({"code": "device_not_mapped", "file": source})
            continue
        total = sum(p["chars"] for p in merged_pages)
        scan = [p["page"] for p in merged_pages if p["state"] == "pending_recognition"]
        rec = {"seq": seq, "dir": Path(record["path"]).parent.name, "file": Path(record["path"]).name,
               "path": record["path"], "source_file": source, "source_sha256": record["source_sha256"],
               "kind": record["kind"], "ext": Path(record["path"]).suffix.lower(), "bytes": record["bytes"],
               "pages": record["page_count"], "page_texts": merged_pages, "total_chars": total,
               "avg_chars": round(total / len(merged_pages), 1) if merged_pages else 0,
               "likely_scan": bool(scan), "scan_pages": scan, "error": record.get("error")}
        key = sha256_file(Path(record["path"]))[:12]
        # Include a path digest: equal content in two files must not overwrite one another.
        import hashlib
        path_key = hashlib.sha256(source.encode("utf-8")).hexdigest()[:10]
        rec["corpus_file"] = str(work_dir / "att_corpus" / f"eq{seq:02d}_{record['kind']}_{key}_{path_key}.json")
        corpus.append(rec)
    annex = _find_annex(config, inventory)
    import parse_att3_params as parser
    devices, tech, stars, _, native_rows = parser.parse_att3(annex)
    annex_rec = next(r for r in inventory if Path(r["path"]) == annex)
    if annex_rec["source_file"] in imported_map:
        # Reuse the same existing parser with merged page text, without changing
        # its globals or creating a substitute PDF.
        rows = [(p["page"], line.strip()) for p in annex_rec["pages"]
                for line in p["text"].splitlines() if line.strip()]
        globals_copy = dict(parser.parse_att3.__globals__, extract_lines=lambda explicit_path: rows)
        adapted = types.FunctionType(parser.parse_att3.__code__, globals_copy,
                                     parser.parse_att3.__name__, parser.parse_att3.__defaults__)
        devices, tech, stars, _, _ = adapted(annex)
    if not devices:
        raise ValueError("技术参数PDF未得到设备条款，请先从识别侧导入该文件的结果")
    annex_sources = {p["page"]: p for p in annex_rec["pages"]}
    def bind_groups(record):
        for group in record.get('group_path', []):
            parent_page = annex_sources.get(group.get('page'), {})
            group['sources'] = [{'file':annex_rec['source_file'], 'page':group.get('page'),
                'source_sha256':annex_rec['source_sha256'], 'how':parent_page.get('source','text_layer')}]
            group['needs_review'] = parent_page.get('needs_review',True)
    for d in devices:
        d["sources"] = [{"file": annex_rec["source_file"], "page": d["page_start"],
                         "source_sha256": annex_rec["source_sha256"]}]
        d["evidence_files"] = [r["source_file"] for r in corpus if r["seq"] == d["seq"]]
        for param in d["params"]:
            bind_groups(param)
            pg = annex_sources.get(param.get("page"), {})
            param["sources"] = [{"file": annex_rec["source_file"], "page": param.get("page"),
                "source_sha256": annex_rec["source_sha256"], "how": pg.get("source", "text_layer")}]
            param["needs_review"] = pg.get("needs_review", True)
    for rec in tech + stars:
        bind_groups(rec)
        pg = annex_sources.get(rec.get("page"), {})
        rec["sources"] = [{"file": annex_rec["source_file"], "page": rec.get("page"),
                          "source_sha256": annex_rec["source_sha256"], "how": pg.get("source", "text_layer")}]
        rec["needs_review"] = pg.get("needs_review", True)
    if len(devices) != 45:
        warnings.append({"code": "device_count_review", "message": f"技术参数解析到{len(devices)}种设备，请核对清单"})
    seqs = [d["seq"] for d in devices]
    if len(seqs) != len(set(seqs)):
        raise ValueError("技术参数PDF解析出重复设备序号，需核对原文")
    brand_model = {str(d["seq"]): _brand_model(d["seq"], corpus) for d in devices}
    req = {"source": "原始技术参数PDF文字层及可选识别交接；不读取V8", "devices": [
        {k: d[k] for k in ("seq", "name", "n_params", "n_star", "sources")} for d in devices],
        "tech_params": tech, "star_clauses": stars, "structure": [], "business_qualification": [],
        "business_requirements_status": "pending_review",
        "counts": {"devices": len(devices), "tech_params": len(tech), "star_params": len(stars)}}
    summary = {"n_files": len(corpus), "n_scan_or_lowtext": sum(bool(r["scan_pages"]) for r in corpus),
               "n_errors": sum(bool(r.get("error")) for r in corpus),
               "by_kind": dict(Counter(r["kind"] for r in corpus)), "index": [
                   {k: r[k] for k in ("seq", "file", "source_file", "source_sha256", "kind", "ext", "bytes", "pages", "total_chars", "avg_chars", "likely_scan", "scan_pages", "error", "corpus_file")} for r in corpus]}
    states = Counter(p["state"] for r in status_documents for p in r["pages"])
    pending_pages = states["pending_recognition"]
    review_pages = sum(bool(p["needs_review"]) for r in status_documents for p in r["pages"])
    extract_errors = sum(bool(r.get("error")) for r in inventory)
    ready = not pending_pages and not review_pages and not extract_errors
    status = {"recognition_run": False, "reference_answer_used": False,
              "recognition_handoff": str(Path(recognition_path).resolve()) if recognition_path else None,
              "recognition_handoff_sha256": sha256_file(Path(recognition_path)) if recognition_path else None,
              "import_documents": [{k: d[k] for k in ("source_file", "source_sha256", "source_hash_verified", "metadata")}
                                   for d in imported["documents"]],
              "ready": ready, "ready_for_generation": ready,
              "pending_pages": pending_pages, "needs_review_pages": review_pages,
              "scope": "文字导入就绪状态，不代表参数、品牌或投标合规性已确认",
              "counts": {"documents": len(inventory), "devices": len(devices), "tech_params": len(tech),
                         "device_attachment_files": len(corpus), "pending_pages": pending_pages,
                         "needs_review_pages": review_pages, "extract_errors": extract_errors, **states},
              "import_counts": imported["counts"], "documents": status_documents, "warnings": warnings}
    outputs = {"devices": work_dir / "devices.json", "requirements": work_dir / "requirements.json",
               "corpus_index": work_dir / "att_corpus" / "index.json",
               "attachments_inventory": work_dir / "r9" / "attachments_inventory.json",
               "brand_model": work_dir / "r9" / "brand_model_r9.json",
               "recognition_status": work_dir / "recognition_status.json"}
    from entity_source_bridge import extract_profile
    outputs["entity_profile"] = work_dir / "entity_profile.json"
    source_profile = extract_profile(inventory, project.get("bidder_name", ""), root)
    generated = {outputs[key]: data for key, data in (
        ("devices", devices), ("requirements", req), ("corpus_index", summary),
        ("attachments_inventory", attachment_pairs), ("brand_model", brand_model), ("recognition_status", status),
        ("entity_profile", source_profile))}
    generated.update({Path(r["corpus_file"]): r for r in corpus})
    # Validate/serialize the whole batch before replacing any prior inputs.
    serialized = {path: json.dumps(data, ensure_ascii=False, indent=2) + "\n" for path, data in generated.items()}
    work_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".prepare-inputs-", dir=work_dir.parent) as staging:
        for path, text in serialized.items():
            staged = Path(staging) / path.relative_to(work_dir)
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(text, encoding="utf-8")
        for path in serialized:
            path.parent.mkdir(parents=True, exist_ok=True)
            (Path(staging) / path.relative_to(work_dir)).replace(path)
    # eq*.json is the reserved generated-corpus namespace. Do not leave old
    # files from earlier data/recognition runs available to glob-based consumers.
    current = {Path(r["corpus_file"]).name for r in corpus}
    for old in (work_dir / "att_corpus").glob("eq*.json"):
        if old.name not in current:
            old.unlink()
    return {"outputs": {k: str(v) for k, v in outputs.items()}, "counts": status["counts"],
            "recognition_status": status, "warnings": warnings}

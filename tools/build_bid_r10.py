#!/usr/bin/env python3
"""按「官方招标文件 + 制作标书模版」生成本地标书，附件取自「生成初版标书所需资料」。
不调用任何外部 LLM/OCR API。不把证件号、姓名等写入日志。
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from repo_paths import load_paths
from bid_model import load_model, devices_for_render, requirements_for_render, brands_for_render, judgement_index
from bid_pipeline import cite_evidence, qualification_content, star_content, CREDIT_SITES
from entity_sections import add_basic_sections, add_performance_section, identity_paragraphs, signature_paragraphs, entity_content_status
from entity_sections import finish_performance_table_typography
from project_sections import project_data, letter, warranty, commercial_items, plan_sections, quote_placeholder, offered_parameter, quote_data, QUOTE_HEADERS, select_evidence_pages, load_quote_row_splits, load_quote_group_styles, append_quote_total, apply_section_profile, clear_cover_section_breaks

import numpy as np
import pymupdf
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, Mm
from docx.table import Table
from docx.text.paragraph import Paragraph
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import layout_spec as spec  # noqa: E402
from generate_docx import convert_to_pdf, set_run_font  # noqa: E402

PATHS = load_paths(ROOT)
MODEL_PATH = Path(os.environ.get('BID_MODEL_PATH') or ROOT/'work/bid_model.json')
EXPECTED_FINGERPRINT = os.environ.get('BID_INPUT_FINGERPRINT')
if not EXPECTED_FINGERPRINT:
    from run_generation import input_signature
    EXPECTED_FINGERPRINT = input_signature()
BID_MODEL = load_model(MODEL_PATH, expected_fingerprint=EXPECTED_FINGERPRINT)
PROJECT = BID_MODEL['project_snapshot']
MODEL_INDEX = judgement_index(BID_MODEL)
DECISION_SUMMARY = BID_MODEL['decision']['summary']
PACKAGE_CEILING = float(PROJECT['package_ceiling'])
RECOGNITION_EXTERNAL = os.environ.get("BID_RECOGNITION_EXTERNAL", "0") == "1"
PDF_IMAGE_PASSTHROUGH = os.environ.get("BID_PDF_IMAGE_PASSTHROUGH", "1") == "1"
DRAFT_ONLY = os.environ.get("BID_DRAFT_ONLY", "0") == "1"
DRAFT_MODE = os.environ.get("BID_DRAFT_MODE", "0") == "1" or DRAFT_ONLY
OUT_DIR = Path(os.environ.get("BID_OUT_DIR") or (ROOT / "output" / "generated-r10"))  # r9：r2–r8 产物保持原样
PIC_LOG: list = []
from bid_r3_fixes import resolve_bid_date, fit_picture_width_cm, apply_page_numbering, date_consistency_report  # noqa: E402
BID_DATE_SRC = resolve_bid_date()
CACHE = ROOT / "work" / "att_cache_r10"  # r9：独立缓存，r3–r8 缓存不动
from bid_r6_fixes import page_kind, compress_for_embed  # noqa: E402
EMBED_DPI, EMBED_Q = int(os.environ.get("BID_EMBED_DPI", "0")), int(os.environ.get("BID_EMBED_Q", "62"))  # r7：项目负责人 选原分辨率（0=不降采样），JPEG q62
import bid_r2_helpers as _r2h, bid_r4_fixes as _r4f  # noqa: E402
import polish_r7  # noqa: E402
PAGE_CLASS_LOG: list = []
from skew_r5 import deskew as r4_deskew  # noqa: E402
from bid_r5_fixes import classify_equip_file, CaptionRegistry, KIND_LABEL, audit_captions  # noqa: E402
CAPS = CaptionRegistry()
EQUIP_CLASS_LOG: list = []
DESKEW_LOG: dict = {}
DEVICES = devices_for_render(BID_MODEL)
REQ = requirements_for_render(BID_MODEL)

EA = spec.FONT_BODY_EA
ASC = spec.FONT_ASCII_FALLBACK if True else spec.FONT_ASCII


def log(msg: str):
    print(msg, flush=True)


def set_font(run, size=14, bold=False, ea=EA):
    set_run_font(run, ea=ea, ascii_name=ASC, size_pt=size, bold=bold)


def add_run(p, text, size=14, bold=False, ea=EA):
    r = p.add_run(text)
    set_font(r, size=size, bold=bold, ea=ea)
    return r


def style_or_normal(doc, name):
    try:
        doc.styles[name]
        return name
    except KeyError:
        return "Normal"


def insert_p_after(paragraph: Paragraph, text="", style=None) -> Paragraph:
    new_p = OxmlElement("w:p")
    paragraph._p.addnext(new_p)
    new_para = Paragraph(new_p, paragraph._parent)
    if style:
        try:
            new_para.style = style
        except Exception:
            pass
    new_para.paragraph_format.first_line_indent = Pt(0)
    new_para.paragraph_format.space_after = Pt(2)
    new_para.paragraph_format.space_before = Pt(0)
    if text:
        add_run(new_para, text)
    return new_para


def insert_table_after(paragraph: Paragraph, rows, cols) -> Table:
    tbl = OxmlElement("w:tbl")
    paragraph._p.addnext(tbl)
    # create via a temp table at end then move? easier: use doc.add_table then move xml
    # We'll construct minimal tbl and wrap
    doc = paragraph.part.document if hasattr(paragraph, "part") else None
    # Use body
    table = Table(tbl, paragraph._parent)
    # python-docx Table needs tblGrid and rows – use document.add_table then relocate
    return None


def style_table(table: Table, *, header_repeat=None):
    """V8 风格：全框线 sz=2（0.25pt），长表重复表头，行不可分割。"""
    tblPr = table._tbl.tblPr
    if tblPr is None:
        tblPr = OxmlElement("w:tblPr")
        table._tbl.insert(0, tblPr)
    old = tblPr.find(qn("w:tblBorders"))
    if old is not None:
        tblPr.remove(old)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "2")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
        borders.append(el)
    tblPr.append(borders)
    # r3：所有带表头的表（≥2 行）首行设 w:tblHeader，跨页即重复表头（r2 仅 ≥15 行的表）
    repeat = header_repeat if header_repeat is not None else (len(table.rows) >= 2)
    for i, row in enumerate(table.rows):
        trPr = row._tr.get_or_add_trPr()
        if trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))
        if i == 0 and repeat and trPr.find(qn("w:tblHeader")) is None:
            trPr.append(OxmlElement("w:tblHeader"))
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.first_line_indent = Pt(0)
                for r in p.runs:
                    set_font(r, size=14, bold=bool(r.bold))


def add_table_at_end(doc: Document, headers, rows, col_w=None) -> Table:
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_run(p, h, size=14, bold=True)
    for r_i, row in enumerate(rows, 1):
        for c_i, val in enumerate(row):
            cell = table.rows[r_i].cells[c_i]
            cell.text = ""
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if c_i >= 2 else WD_ALIGN_PARAGRAPH.CENTER
            add_run(p, str(val), size=14, bold=False)
    style_table(table)
    return table


def add_heading(doc, text, level=1):
    style = f"Heading {level}"
    try:
        p = doc.add_paragraph(style=style)
    except Exception:
        p = doc.add_paragraph()
    p.clear() if hasattr(p, "clear") else None
    # 避免模板样式未含显式字体：先空段再写入 run
    if p.runs:
        for r in list(p.runs):
            r._element.getparent().remove(r._element)
    p.paragraph_format.first_line_indent = Pt(0)
    p.paragraph_format.space_before = Pt(spec.H1_SPACE_BEFORE_PT)
    p.paragraph_format.space_after = Pt(spec.H1_SPACE_AFTER_PT)
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    p.paragraph_format.line_spacing = Pt(20)
    if level == 1:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_run(p, text, size=14, bold=True)
    return p


def _np_hl(p):
    """r10：「未提供」段落醒目标注（红字、加粗、黄底），字体字号沿用正文。"""
    from docx.enum.text import WD_COLOR_INDEX
    from docx.shared import RGBColor
    for r in p.runs:
        r.bold = True
        r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
        r.font.highlight_color = WD_COLOR_INDEX.YELLOW
    return p


def add_body(doc, text, *, center=False, bold=False):
    p = doc.add_paragraph()
    p.style = style_or_normal(doc, "Normal")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.first_line_indent = Pt(0)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    p.paragraph_format.line_spacing = Pt(20)
    add_run(p, text, size=14, bold=bold)
    return p


def estimate_skew(arr, search=5.0, step=0.25):
    if arr.ndim == 3:
        arr = arr.mean(axis=2)
    h, w = arr.shape
    if max(h, w) > 900:
        arr = arr[:: max(1, h // 800), :: max(1, w // 800)]
    bw = arr < 200 if arr.mean() > 127 else arr > 55
    rows, cols = np.any(bw, axis=1), np.any(bw, axis=0)
    if not rows.any() or not cols.any():
        return 0.0, True
    r0, r1 = np.where(rows)[0][[0, -1]]
    c0, c1 = np.where(cols)[0][[0, -1]]
    bw = bw[r0 : r1 + 1, c0 : c1 + 1]
    if bw.size < 400 or bw.mean() < 0.005:
        return 0.0, True
    img = Image.fromarray((bw.astype(np.uint8) * 255))
    best_a, best_v = 0.0, -1.0
    for a in np.arange(-search, search + 1e-9, step):
        rot = img.rotate(float(a), resample=Image.NEAREST, fillcolor=0, expand=False)
        v = float(np.asarray(rot).sum(axis=1, dtype=np.float64).var())
        if v > best_v:
            best_v, best_a = v, float(a)
    return round(best_a, 2), abs(best_a) >= (search - step)


def native_document_pdf(path: Path) -> Path:
    """只在本机渲染原生证明文档，保留全页；源文件仍用于证据SHA校验。"""
    path = Path(path)
    if path.suffix.lower() != ".docx":
        return path
    key = hashlib.sha256(path.read_bytes()).hexdigest()[:20]
    target = CACHE / "native_documents" / key / (path.stem + ".pdf")
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        convert_to_pdf(path, target, timeout=300)
    return target


def render_pdf_pages(pdf_path: Path, out_dir: Path, max_pages=None, dpi=185, page_numbers=None) -> list[Path]:
    """嵌入源页面或已校验的外部修正版；修正版不再旋转或OCR。"""
    from page_asset_bridge import load_page_asset
    out_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(f"{pdf_path}|{pdf_path.stat().st_size}|{pdf_path.stat().st_mtime_ns}|dpi={dpi}|external={RECOGNITION_EXTERNAL}".encode()).hexdigest()[:16]
    doc = pymupdf.open(pdf_path)
    paths = []
    try:
        n = doc.page_count if max_pages is None else min(doc.page_count, max_pages)
        indices = list(range(n)) if page_numbers is None else [page - 1 for page in page_numbers]
        if any(i < 0 or i >= n for i in indices):
            raise ValueError("附件物理页码越界")
        for i in indices:
            # 在任何缓存命中之前校验映射；非法修正版必须阻断，不能悄悄使用原图。
            asset = load_page_asset(ROOT / "work", pdf_path, i + 1)
            asset_sha = hashlib.sha256(Path(asset).read_bytes()).hexdigest() if asset is not None else None
            asset_key = f"_asset{asset_sha[:16]}" if asset_sha else ""
            dest = out_dir / f"{key}{asset_key}_d{dpi}_p{i+1:03d}.jpg"
            side = dest.with_suffix(".deskew.json")
            if dest.is_file() and dest.stat().st_size > 1000 and side.is_file():
                DESKEW_LOG[dest.name] = json.loads(side.read_text(encoding="utf-8"))
                paths.append(dest)
                continue
            if asset is not None:
                with Image.open(asset) as source_image:
                    img = source_image.convert("RGB")
                rec = {"applied":False,"rotation_deg":0,"page_asset_applied":True,"asset_sha256":asset_sha,
                       "recognition":"external_page_asset","class":{"kind":"unverified"}}
            else:
                page = doc[i]
                pix = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=False)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                if RECOGNITION_EXTERNAL:
                    rec = {"applied":False,"rotation_deg":0,"recognition":"external_pending","class":{"kind":"unverified"}}
                else:
                    img,rec = r4_deskew(img.convert("RGB"))
            rec.update({"src":pdf_path.name,"src_page":i+1})
            DESKEW_LOG[dest.name] = rec
            img.convert("RGB").save(dest,"JPEG",quality=82,optimize=True)
            side.write_text(json.dumps(rec,ensure_ascii=False),encoding="utf-8")
            paths.append(dest)
        return paths
    finally:
        doc.close()


def render_image_file(path: Path, out_dir: Path) -> Path:
    from page_asset_bridge import load_page_asset
    out_dir.mkdir(parents=True, exist_ok=True)
    asset = load_page_asset(ROOT / "work", path, 1)
    asset_sha = hashlib.sha256(Path(asset).read_bytes()).hexdigest() if asset is not None else None
    token = f"{path}|{path.stat().st_size}|{path.stat().st_mtime_ns}|external={RECOGNITION_EXTERNAL}"
    if asset_sha:
        token += f"|asset={asset_sha}"
    dest = out_dir / (hashlib.sha256(token.encode()).hexdigest()[:16] + path.suffix.lower())
    side = dest.with_suffix(".deskew.json")
    if dest.is_file() and side.is_file():
        DESKEW_LOG[dest.name] = json.loads(side.read_text(encoding="utf-8"))
        return dest
    with Image.open(asset if asset is not None else path) as source_image:
        image = source_image.convert("RGB")
    if asset is not None:
        rec = {"applied":False,"rotation_deg":0,"page_asset_applied":True,"asset_sha256":asset_sha,
               "recognition":"external_page_asset","class":{"kind":"unverified"}}
    elif RECOGNITION_EXTERNAL:
        rec = {"applied":False,"rotation_deg":0,"recognition":"external_pending","class":{"kind":"unverified"}}
    else:
        image,rec = r4_deskew(image)
    rec.update({"src":path.name,"src_page":1})
    DESKEW_LOG[dest.name] = rec
    if dest.suffix in (".jpg",".jpeg"):
        image.save(dest,"JPEG",quality=80)
    else:
        image.save(dest)
    side.write_text(json.dumps(rec,ensure_ascii=False),encoding="utf-8")
    return dest


def add_picture(doc, img_path: Path, width_cm=16.0, *, caption_reserve_cm=2.2):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Pt(0)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.keep_together = True
    # 图片段落不可使用固定行距，否则会被裁切到 20pt
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    p.paragraph_format.line_spacing = 1.0
    run = p.add_run()
    # r3：按当前节版心等比缩放（宽 ≤ 版心宽-0.1cm；图+题注高 ≤ 版心高）
    w_fit, info = fit_picture_width_cm(doc.sections[-1], Path(img_path), width_cm, caption_reserve_cm=caption_reserve_cm)
    info["img"] = Path(img_path).name
    # r6/r7：按显示宽度下采样到 EMBED_DPI（r7 为 0=不降采样）、JPEG 质量 EMBED_Q 后嵌入
    if EMBED_Q > 0:
        emb = compress_for_embed(Path(img_path), w_fit, CACHE / "embed", EMBED_DPI, EMBED_Q)
        with Image.open(emb) as _im:
            info["embed_wpx"] = _im.width
        info["embed_img"] = emb.name
        info["eff_dpi_before_compress"] = info["eff_dpi"]
        info["eff_dpi"] = round(info["embed_wpx"] / (w_fit / 2.54), 1)
        info["embed_q"] = EMBED_Q
        img_path = emb
    PIC_LOG.append(info)
    shape = run.add_picture(str(img_path), width=Cm(w_fit))
    # r3：显式 dist*=0。python-docx 不写该属性时 LibreOffice 按 0.125in(≈0.32cm) 默认环绕间距处理，
    # 图宽 >版心-0.64cm 时不再居中而右溢（r2 实测 x0 恒为左边距+9pt）
    for k in ("distT", "distB", "distL", "distR"):
        shape._inline.set(k, "0")
    return p


def add_caption(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Pt(0)
    p.paragraph_format.keep_with_next = False
    p.paragraph_format.keep_together = True
    add_run(p, text, size=14, bold=False)
    if PIC_LOG and "caption" not in PIC_LOG[-1]:
        PIC_LOG[-1]["caption"] = text
    return p


def classify_entity(path: Path) -> str:
    name = path.name
    mapping = [
        ("营业执照", "营业执照"),
        ("法定代表人", "法定代表人证明"),
        ("纳税", "纳税及社会保险缴纳凭证"),
        ("保险", "纳税及社会保险缴纳凭证"),
        ("业绩", "类似项目业绩证明"),
        ("QMS", "质量管理体系证书"),
        ("OHSMS", "职业健康安全管理体系证书"),
        ("EMS", "环境管理体系证书"),
    ]
    for k, v in mapping:
        if k in name:
            return v
    return "资格证明文件"


def collect_attachments():
    att = Path(PATHS["attachments_dir"])
    entity = []
    equip = defaultdict(lambda: {"confirm": [], "brochure": [], "other": []})
    for p in sorted(att.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in {".pdf", ".jpg", ".jpeg", ".png", ".docx"}:
            continue
        rel = p.relative_to(att).as_posix()
        if "投标主体" in rel:
            entity.append(p)
            continue
        if "设备信息" not in rel:
            continue
        m = re.search(r"包\s*" + re.escape(str(PROJECT["package_no"])) + r"[-—_]0*(\d+)", p.as_posix())
        if not m:
            continue
        seq = int(m.group(1))
        if p.suffix.lower() in {".pdf", ".jpg", ".jpeg", ".png", ".docx"}:
            # r5：去掉设备名后按关键词判定真实类别（r4 前：文件名含「参数」即归确认函，设备名含「参数」时误归）
            kind, why = classify_equip_file(p)
            if p.suffix.lower() == ".pdf":
                old = "confirm" if re.search(r"确认|参数|偏离", p.name) else ("brochure" if re.search(r"彩页", p.name) else "other")
            else:
                old = "brochure"
            EQUIP_CLASS_LOG.append({"seq": seq, "file": p.name, "kind_r4": old, "kind_r5": kind, "basis": why})
            equip[seq][kind].append(p)
    return entity, equip


# 正文及履约参数来自本机项目确认配置，不复用历史项目事实。
COMMITMENT_STAR = "{STAR_COMMIT}\n\n各项技术响应及引用证明材料见6.1节。待确认条款须在正式递交前逐条核验，不以总体声明替代参数证明。"


def scheme_implementation():
    return plan_sections("implementation", PROJECT)


def scheme_service():
    return plan_sections("service", PROJECT)


def scheme_training():
    return plan_sections("training", PROJECT)



def clear_body_keep_cover(doc: Document):
    """保留封面（首个 Heading 之前），删除模板占位章节，避免与生成正文重复。"""
    body = doc.element.body
    start = None
    for child in list(body.iterchildren()):
        if child.tag == qn("w:p"):
            p = Paragraph(child, doc)
            st = ((p.style.name if p.style else "") or "").lower()
            if st.startswith("heading") or "标题" in st:
                start = child
                break
    if start is None:
        return
    el = start
    while el is not None:
        nxt = el.getnext()
        if el.tag == qn("w:sectPr"):
            break
        parent = el.getparent()
        parent.remove(el)
        el = nxt


def apply_document_styles(doc: Document):
    from generate_docx import set_style_font
    mapping = [
        ("Normal", 14, False),
        ("Title", 48, True),
        ("Heading 1", 14, True),
        ("Heading 2", 14, True),
        ("Heading 3", 14, True),
    ]
    for name, size, bold in mapping:
        try:
            st = doc.styles[name]
        except KeyError:
            continue
        set_style_font(st, EA, ASC, size, bold=bold)
        pf = st.paragraph_format
        pf.first_line_indent = Pt(0)
        if name == "Normal":
            pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            pf.line_spacing = Pt(20)
            pf.space_after = Pt(4)
        elif name.startswith("Heading"):
            pf.space_before = Pt(spec.H1_SPACE_BEFORE_PT)
            pf.space_after = Pt(spec.H1_SPACE_AFTER_PT)
            pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            pf.line_spacing = Pt(20)
            if name == "Heading 1":
                pf.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif name == "Title":
            pf.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pf.space_after = Pt(12)
    for st in doc.styles:
        name = st.name or ""
        if name.startswith("投标"):
            set_style_font(st, EA, ASC, 14, bold=False)
    # 封面：文题居中并写字体；不改写封面栏位中的空格占位
    for p in doc.paragraphs:
        st = (p.style.name if p.style else "") or ""
        if st == "Title" or (p.text or "").strip() == "投标文件":
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.first_line_indent = Pt(0)
            if not p.runs:
                add_run(p, "投标文件", size=48, bold=True)
            else:
                for r in p.runs:
                    set_font(r, size=48, bold=True)
        elif st.startswith("投标"):
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            p.paragraph_format.line_spacing = Pt(20)
            for r in p.runs:
                if (r.text or "").strip() or True:
                    set_font(r, size=14, bold=bool(r.bold))


def polish_document(doc: Document):
    """生成后补齐字体、行距、表格边框，覆盖残留封面 run。"""
    for p in doc.paragraphs:
        st = ((p.style.name if p.style else "") or "")
        # An attachment label belongs with its first content/status line.
        if p.text.strip().startswith("附件："):
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.keep_together = True
        if st.lower().startswith("heading") or "标题" in st:
            p.paragraph_format.space_before = Pt(spec.H1_SPACE_BEFORE_PT)
            p.paragraph_format.space_after = Pt(spec.H1_SPACE_AFTER_PT)
            p.paragraph_format.first_line_indent = Pt(0)
            for r in p.runs:
                set_font(r, size=14, bold=True)
        elif st == "Title":
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for r in p.runs:
                set_font(r, size=48, bold=True)
        else:
            has_drawing = bool(p._p.findall(".//" + qn("w:drawing"))) or "w:drawing" in p._p.xml
            if has_drawing:
                p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
                p.paragraph_format.line_spacing = 1.0
            elif p.paragraph_format.line_spacing is None:
                p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
                p.paragraph_format.line_spacing = Pt(20)
            p.paragraph_format.first_line_indent = Pt(0)
            for r in p.runs:
                rPr = r._element.find(qn("w:rPr"))
                fonts = rPr.find(qn("w:rFonts")) if rPr is not None else None
                if fonts is None or not fonts.get(qn("w:eastAsia")):
                    set_font(r, size=14 if (r.font.size is None) else (r.font.size.pt or 14), bold=bool(r.bold))
    for tbl in doc.tables:
        style_table(tbl)
        finish_performance_table_typography(tbl)


def build():
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    tmpl_dir = Path(PATHS["template_dir"])
    # Prefer 2.3 (AI-refined counterpart of the template); fallback 2.1
    tmpl = None
    for p in sorted(tmpl_dir.glob("*.docx")):
        if "2.3" in p.name or "成品对照" in p.name:
            tmpl = p
            break
    if tmpl is None:
        tmpl = next(p for p in tmpl_dir.glob("*.docx") if "提示词" not in p.name)
    dest = OUT_DIR / "bid_from_template.docx"
    log(f"BASE_TEMPLATE size={tmpl.stat().st_size}")

    doc = Document(str(tmpl))
    # Standardize section margins toward V8 first-section defaults (don't destroy landscape if any)
    for sec in doc.sections:
        w, h = sec.page_width, sec.page_height
        # only touch portrait-like
        if w and h and w <= h:
            sec.top_margin = Cm(spec.MARGIN_TOP_CM)
            sec.bottom_margin = Cm(spec.MARGIN_BOTTOM_CM)
            sec.left_margin = Cm(spec.MARGIN_LEFT_CM)
            sec.right_margin = Cm(spec.MARGIN_RIGHT_CM)
            sec.page_width = Mm(210)
            sec.page_height = Mm(297)
        # footer page field: keep if already present

    apply_document_styles(doc)
    clear_body_keep_cover(doc)

    clear_cover_section_breaks(doc)
    layout_roles = ["front"]
    apply_section_profile(doc.sections[0], PROJECT.get("layout_profile"), "front")

    def start_layout_section(role, *, landscape):
        section = _r2h.add_oriented_section(doc, landscape=landscape)
        apply_section_profile(section, PROJECT.get("layout_profile"), role)
        layout_roles.append(role)
        return section

    # 封面与目录只有分页，没有额外分节。
    page_break = doc.add_paragraph()
    page_break.paragraph_format.first_line_indent = Pt(0)
    page_break.add_run().add_break(WD_BREAK.PAGE)

    # 封面非个人字段（项目/公司/包号/日期）来自文件夹 1 与 3，不取自 V8
    from bid_r2_helpers import (
        fill_cover, add_toc_field, load_ceilings,
        fmt_money, patch_settings_update_fields,
        collect_docx_headings, write_populated_toc,
    )
    fill_cover(doc, project=PROJECT, bid_date=BID_DATE_SRC["cn"], add_run_fn=add_run)
    if DRAFT_MODE:
        title = next((paragraph for paragraph in doc.paragraphs if paragraph.text.strip() == "投标文件" or paragraph.style.name == "Title"), doc.paragraphs[0])
        notice = insert_p_after(title, "核查稿 待确认")
        notice.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in notice.runs:
            set_font(run, size=16, bold=True)

    # Title page already kept from template. TOC 使用域，不用静态页码列表。
    add_toc_field(doc, page_break=False, set_font_fn=set_font, add_run_fn=add_run)
    # 投标函从新纵向节开始，封面和目录共用前一节。
    start_layout_section("letter", landscape=False)

    entity_status = entity_content_status(PROJECT, BID_DATE_SRC)
    signature_locations = []

    def source_body_only(texts):
        # 项目确认声明保留正文，签署字段统一使用同一个投标人、签署人与投标日期。
        for text in texts:
            if re.match(r"^\s*(?:投标人(?:名称)?\s*[:：]|法定代表人或委托代理人\s*[:：]|日\s*期\s*[:：]|\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*$)", text):
                continue
            yield text

    def append_signature(section, signer=True):
        label=(PROJECT.get('signature_label_by_section') or {}).get(section,'投标人名称')
        paragraphs = signature_paragraphs(PROJECT, BID_DATE_SRC,bidder_label=label)
        for text in paragraphs if signer else (paragraphs[0], paragraphs[-1]):
            add_body(doc, text)
        signature_locations.append(section)

    add_heading(doc, "1、投标函", 1)
    for para in source_body_only(letter(PROJECT, BID_DATE_SRC["cn"])):
        add_body(doc, para)
    append_signature("1")

    start_layout_section("quote", landscape=True)
    add_heading(doc, "投标函附录-分项报价表", 2)
    if PROJECT.get('form_template'):add_body(doc,f"（包 {PROJECT['package_no']}）")
    add_body(doc, "数量、单位与最高限价取自官方限价清单；投标单价、合价及总价保留报价空栏，由投标人填写。各项单价不得超过相应最高限价。包" + str(PROJECT["package_no"]) + "最高限价合计" + fmt_money(PACKAGE_CEILING) + "元。")
    ceilings = load_ceilings()
    # r8：先套用判定叠加层得到设备汇总；品牌/型号仅从厂家参数确认函本地提取，读不准的留【待填】
    JUDGEMENT_INDEX = MODEL_INDEX
    BRAND_MODEL = brands_for_render(BID_MODEL)
    BRAND_MODEL = {int(k): v for k, v in BRAND_MODEL.items()}
    (OUT_DIR / "brand_model_r10.json").write_text(json.dumps(BRAND_MODEL, ensure_ascii=False, indent=1), encoding="utf-8")
    from bid_r2_helpers import mark_pending

    def fill_pending_cells_one(cell, marker="【待填】"):
        p = cell.paragraphs[0]
        for r in list(p.runs):
            r._element.getparent().remove(r._element)
        mark_pending(p.add_run(), marker)
    QUOTE_GROUP_STYLES = load_quote_group_styles(DEVICES, PROJECT)
    quote_rows, quote_groups, quote_mapping = quote_data(DEVICES, JUDGEMENT_INDEX, BRAND_MODEL, ceilings, PROJECT,
                                                       load_quote_row_splits(PROJECT), return_mapping=True,
                                                       group_styles=QUOTE_GROUP_STYLES, require_frozen_segments=True)
    (OUT_DIR / "quote_row_mapping.json").write_text(json.dumps({"semantic_parameters":sum(len(device.get('params') or []) for device in DEVICES),
        "display_rows":len(quote_rows),"rows":quote_mapping},ensure_ascii=False,indent=2),encoding="utf-8")
    qtable = add_table_at_end(doc, QUOTE_HEADERS, quote_rows)
    # 逐参数展开，与招标格式及V8列顺序一致；设备共用字段纵向合并。
    for seq, first, last in quote_groups:
        if first != last:
            for col in (0, 1, 2, 3, 7, 8, 9, 10, 11):
                value = qtable.rows[first].cells[col].text
                merged = qtable.rows[first].cells[col].merge(qtable.rows[last].cells[col])
                merged.text = value
    _sec = doc.sections[-1]
    _avail = _sec.page_width - _sec.left_margin - _sec.right_margin
    _rel = [0.6, 1.4, 1.7, 1.2, 4.0, 4.0, 1.1, 0.6, 0.6, 1.0, 1.0, 1.3]
    from docx.shared import Emu
    qtable.autofit = False
    for row in qtable.rows:
        for col, cell in enumerate(row.cells):
            cell.width = Emu(int(_avail * _rel[col] / sum(_rel)))
    for col, gridcol in enumerate(qtable._tbl.tblGrid.findall(qn("w:gridCol"))):
        gridcol.set(qn("w:w"), str(int(_avail * _rel[col] / sum(_rel) / 635)))
    _layout = OxmlElement("w:tblLayout")
    _layout.set(qn("w:type"), "fixed")
    qtable._tbl.tblPr.append(_layout)
    style_table(qtable)
    for row in qtable.rows[1:]:
        for col in (2, 3, 5, 11):
            if row.cells[col].text.strip() in ("【待填】", "未提供", "【待确认】"):
                fill_pending_cells_one(row.cells[col], row.cells[col].text.strip())
    append_quote_total(qtable, PROJECT)
    style_table(qtable)
    from form_content import form_paragraphs
    for note in form_paragraphs(PROJECT,'quote_notes'):add_body(doc,note)
    build._quote_groups = quote_groups
    build._qtable = qtable
    add_body(doc, f"投标总价（{len(DEVICES)}项合价合计）：{quote_placeholder(PROJECT)}元。")
    add_body(doc, "品牌与型号取自本次资料的可核验来源；未识别或来源冲突者保留待确认。偏离情况由6.1逐条结论汇总，证明材料页码在PDF导出后回填。")
    start_layout_section("entity", landscape=False)

    add_heading(doc, "2、投标保证金", 1)
    for note in form_paragraphs(PROJECT,'bond_notes'):add_body(doc,note)
    add_body(doc, "我方承诺按照招标文件投标人须知前附表规定的金额、形式和时限提交投标保证金，并将其作为投标的一部分。如在正式递交前已取得缴付凭证，凭证附于本章；保证金缴付凭证按招标文件规定提交。")

    add_heading(doc, "3、投标人基本情况", 1)
    add_heading(doc, "3.1 投标人基本情况表", 2)
    entity_status["basic_render"] = add_basic_sections(doc, PROJECT, add_table_at_end, add_body)
    append_signature("3.1", signer=False)

    add_heading(doc, "3.2 投标人资格相关资料", 2)
    for note in form_paragraphs(PROJECT,'qualification_requirements')+form_paragraphs(PROJECT,'tax_requirements'):
        add_body(doc,note)
    add_body(doc, "本章按招标资格要求附具证明材料，内容以所附原件扫描件为准。")
    entity, equip = collect_attachments()
    att_counts = {"entity_files": 0, "entity_pages": 0, "equip_files": 0, "equip_pages": 0}
    entity_chapter_log = []

    def embed_entity(files, section):
        for path in files:
            role = classify_entity(path)
            title = add_body(doc, f"附件：{role}", bold=True)
            source_note = add_body(doc, "（原件扫描，内容以图像为准。）")
            # Keep each attachment label and note with its first original page.
            for paragraph in (title, source_note):
                paragraph.paragraph_format.keep_with_next = True
                paragraph.paragraph_format.keep_together = True
            try:
                pages = render_pdf_pages(native_document_pdf(path), CACHE / "entity") if path.suffix.lower() in (".pdf", ".docx") else [render_image_file(path, CACHE / "entity")]
            except Exception as exc:
                raise RuntimeError(f"资格附件渲染失败：{path.name}") from exc
            att_counts["entity_files"] += 1
            att_counts["entity_pages"] += len(pages)
            entity_chapter_log.append({"file":path.name,"role":role,"section":section,"pages":len(pages)})
            for source_page, image in enumerate(pages, 1):
                # The first page also needs space for the two introductory lines.
                add_picture(doc, image, 16.0, caption_reserve_cm=4.0 if source_page == 1 else 2.2)
                add_caption(doc, CAPS.next(section, role, "（附件页）", src=path.name, src_page=source_page))

    legal_files = [path for path in entity if classify_entity(path) == "法定代表人证明"]
    performance_files = [path for path in entity if classify_entity(path) == "类似项目业绩证明"]
    entity_routing = PROJECT.get("entity_attachment_sections") or {}
    if not isinstance(entity_routing, dict):
        raise ValueError("entity_attachment_sections必须是对象")
    certificate_section = entity_routing.get("management_system_certificates", "3.2")
    if type(certificate_section) is not str or certificate_section not in {"3.2", "7"}:
        raise ValueError("管理体系证书只能放在已定义的3.2或7章节")
    certificate_roles = {"质量管理体系证书", "环境管理体系证书", "职业健康安全管理体系证书"}
    certificate_files = [path for path in entity if classify_entity(path) in certificate_roles]
    early_entity_files = [path for path in entity if path not in legal_files and path not in performance_files
                          and (certificate_section == "3.2" or path not in certificate_files)]
    embed_entity(early_entity_files, "3.2")

    add_body(doc, "附件：信用查询截图", bold=True)
    for _site in CREDIT_SITES:
        _np_hl(add_body(doc, f"{_site} 查询截图：未提供"))
    add_heading(doc, "3.3 投标人资格承诺函", 2)
    qualification_rows, commitment_log = qualification_content(PROJECT)
    for text in source_body_only([text for text,status in qualification_rows]):
        add_body(doc, text)
    append_signature("3.3", signer=False)

    add_heading(doc, "3.4 商务要求及技术★条款响应承诺书", 2)
    _star_t, _star_log = star_content(PROJECT)
    commitment_log.append(_star_log)
    (OUT_DIR / "commitment_check_r10.json").write_text(json.dumps(commitment_log, ensure_ascii=False, indent=1), encoding="utf-8")
    for para in source_body_only((_star_t if PROJECT.get("star_commitment") else COMMITMENT_STAR.strip().replace("{STAR_COMMIT}", _star_t)).split("\n")):
        add_body(doc, para)
    append_signature("3.4")
    add_body(doc, f"本包技术参数共 {REQ['counts']['tech_params']} 条，其中★条款 {REQ['counts']['star_params']} 条，分项响应见第 6.1 节。")

    add_heading(doc, "4、投标人代表身份证明", 1)
    add_heading(doc, "法定代表人身份证明书", 2)
    for paragraph in identity_paragraphs(PROJECT, BID_DATE_SRC):
        add_body(doc, paragraph)
    signature_locations.append("4")
    embed_entity(legal_files, "4")

    start_layout_section("performance", landscape=True)
    add_heading(doc, "5、商务文件", 1)
    add_heading(doc, "附表1：企业业绩", 2)
    entity_status["performance_render"] = add_performance_section(doc, PROJECT, add_table_at_end, add_body)
    start_layout_section("proof_and_business", landscape=False)
    embed_entity(performance_files, "5.1")

    add_heading(doc, "5.2 质保期承诺", 2)
    for para in warranty(PROJECT):
        add_body(doc, para)
    append_signature("5.2")

    add_heading(doc, "5.3 商务响应表", 2)
    add_table_at_end(
        doc,
        ["条款", "投标响应", "偏离"],
        commercial_items(PROJECT),
    )

    start_layout_section("technical_index", landscape=True)
    add_heading(doc, "6、技术文件", 1)
    add_heading(doc, "6.1 技术参数响应及证明材料", 2)
    add_body(doc, "设备逐条技术参数及偏离结论见分项报价表。下表为技术证明材料索引，原件按设备顺序附后。")
    from bid_r4_fixes import build_param_rows
    _parameter_rows, join_log = build_param_rows(DEVICES, cite_evidence, judgement_index=MODEL_INDEX)
    (OUT_DIR / "verdict_join_log.json").write_text(json.dumps(join_log, ensure_ascii=False, indent=0), encoding="utf-8")
    (OUT_DIR / "verdict_overlay_r10.json").write_text(json.dumps(DECISION_SUMMARY, ensure_ascii=False, indent=1), encoding="utf-8")
    proof_rows = [(int(d["seq"]), d["name"], BRAND_MODEL.get(int(d["seq"]), {}).get("model", "【待确认】"), "【待填】") for d in DEVICES]
    build._proof_index = add_table_at_end(doc, ["序号", "货物名称", "投标型号", "证明材料页码范围"], proof_rows)
    start_layout_section("technical_attachments", landscape=False)

    page_counts = {}
    for files in equip.values():
        for paths in files.values():
            for path in paths:
                if path.suffix.lower() in (".pdf", ".docx"):
                    source_pdf = pymupdf.open(native_document_pdf(path))
                    try:
                        page_counts[path] = source_pdf.page_count
                    finally:
                        source_pdf.close()
                else:
                    page_counts[path] = 1
    selection_spec = PROJECT.get("evidence_selection")
    if isinstance(selection_spec, dict):
        selection_config = selection_spec
    else:
        selection_path = Path(selection_spec) if selection_spec else ROOT / "work" / "evidence_selection.json"
        if not selection_path.is_absolute():
            selection_path = ROOT / selection_path
        selection_config = json.loads(selection_path.read_text(encoding="utf-8")) if selection_path.is_file() else {}
    selected_pages, selection_report = select_evidence_pages(equip, page_counts, list(JUDGEMENT_INDEX.values()), selection_config, PATHS["package_root"])
    (OUT_DIR / "evidence_selection.json").write_text(json.dumps(selection_report, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"EVIDENCE_SELECTION status={selection_report['status']} pending_devices={len(selection_report['pending_devices'])}")
    from source_illustrations import (load_source_illustrations, require_full_source_attached,
                                      cache_source_illustration, source_illustration_caption)
    illustrations = load_source_illustrations(PROJECT, workspace_root=ROOT.parent,
        package_root=PATHS["package_root"],
        inventory=json.loads((ROOT / "work/recognition_status.json").read_text())["documents"],
        selected_pages=selected_pages)
    illustration_receipts = []
    add_body(doc, "技术证明材料（参数确认函、设备彩页等）按设备顺序附后，以原件图像为准。")
    for d in DEVICES:
        seq = d["seq"]
        name = d["name"].replace("（七）", "")
        files = equip.get(seq, {})
        added = 0
        complete_source_pages = set()
        attachment_heading = add_body(doc, f"附件 6.1.{seq} {name}", bold=True)
        attachment_heading.paragraph_format.keep_with_next = True
        attachment_heading.paragraph_format.keep_together = True
        for kind, cap in KIND_LABEL.items():
            for f in files.get(kind, []):
                physical_pages = selected_pages.get(f, [])
                if not physical_pages:
                    continue
                try:
                    if f.suffix.lower() in (".pdf", ".docx"):
                        pages = render_pdf_pages(native_document_pdf(f), CACHE / f"eq{seq:02d}", page_numbers=physical_pages)
                    else:
                        pages = [render_image_file(f, CACHE / f"eq{seq:02d}")]
                except Exception as exc:
                    log(f"EQUIP_RENDER_FAIL seq={seq} kind={kind} err={type(exc).__name__}")
                    raise RuntimeError(f"设备{seq}附件渲染失败：{f.name}") from exc
                att_counts["equip_files"] += 1
                att_counts["equip_pages"] += len(pages)
                for j, img in zip(physical_pages, pages):
                    add_picture(doc, img, 16.0)
                    # r6：单页内容级归类（只在页内容与文件类别冲突时检查，规则见 bid_r6_fixes）
                    ck = (DESKEW_LOG.get(Path(img).name) or {}).get("class", {}).get("kind", "document")
                    if RECOGNITION_EXTERNAL or (DESKEW_LOG.get(Path(img).name) or {}).get("page_asset_applied"):
                        pk, pinfo = kind, {"recognition": "external_pending", "reclassified": False}
                    else:
                        pk, pinfo = page_kind(kind, j, ck, Path(img))
                    PAGE_CLASS_LOG.append({"seq": seq, "file": f.name, "page": j, "file_kind": kind, "page_kind": pk, **pinfo})
                    add_caption(doc, CAPS.next(f"6.1.{seq}", KIND_LABEL[pk], src=f.name, src_page=j))
                    complete_source_pages.add((f.resolve().relative_to(PATHS["package_root"]).as_posix(), j))
                    added += 1
        for illustration in illustrations.get(seq, []):
            require_full_source_attached(illustration, complete_source_pages)
            image, source_record = cache_source_illustration(illustration, CACHE)
            DESKEW_LOG[image.name] = source_record
            add_picture(doc, image, 12.0)
            PIC_LOG[-1].update(asset_kind="source_illustration", source_file=illustration["source_file"],
                source_page=illustration["source_page"], source_region=illustration["source_region"],
                illustration_role=illustration["role"])
            caption = CAPS.next(f"6.1.{seq}", source_illustration_caption(illustration),
                src=Path(illustration["source_file"]).name, src_page=illustration["source_page"])
            add_caption(doc, caption)
            illustration_receipts.append({**source_record, "device_seq": seq, "caption": caption,
                "illustration_role": illustration["role"],
                "image_path": illustration["image_path"], "image_sha256": illustration["image_sha256"],
                "raw_cache": str(image), "complete_source_page_actually_attached": True})
        if not files.get("confirm"):
            _np_hl(add_body(doc, f"厂家参数确认函（设备 {seq}）：未提供"))
        if added == 0:
            add_body(doc, "本资料包中未检索到该设备的确认函或彩页文件，相关参数保留待核验，正式递交前应补齐证明。")
    (OUT_DIR / "source_illustrations.json").write_text(json.dumps({"kind":"source_illustration",
        "count":len(illustration_receipts), "illustrations":illustration_receipts}, ensure_ascii=False, indent=2), encoding="utf-8")

    add_heading(doc, "6.2 实施方案", 2)
    for title, body in scheme_implementation():
        add_heading(doc, title, 3)
        for paragraph in body:
            add_body(doc, paragraph)

    add_heading(doc, "6.3 售后服务方案", 2)
    for title, body in scheme_service():
        add_heading(doc, title, 3)
        for paragraph in body:
            add_body(doc, paragraph)

    add_heading(doc, "6.4 培训方案", 2)
    for title, body in scheme_training():
        add_heading(doc, title, 3)
        for paragraph in body:
            add_body(doc, paragraph)

    add_heading(doc, "7、投标人需提交的其它材料", 1)
    other_notes=form_paragraphs(PROJECT,'other_notes')
    for note in other_notes or ["（1）招标文件要求的其他材料：如招标人后续澄清要求补充的文件，我方将按期提交。",
                               "（2）投标人认为有必要的其他材料：资格证明与分项技术证明见相应章节附件。"]:
        add_body(doc,note)
    if certificate_section == "7":
        embed_entity(certificate_files, "7")

    # r3：统一页码规则（替代 r2「缺 PAGE 才补」的逻辑，r2 中节1 起页脚只有裸数字）
    t_layout = time.time()
    pgn_plan = apply_page_numbering(doc, set_font, front_sections=(0,), body_start_section=1, layout_profile=PROJECT.get("layout_profile"))
    log(f"LAYOUT_SECTIONS roles={layout_roles}")
    log(f"PGN_PLAN {json.dumps(pgn_plan, ensure_ascii=False)}")

    # r7 润色：先出问题清单，再做格式级安全修改（逐处记录），改后再出一次清单
    _lint_before = polish_r7.lint_document(doc)
    POLISH_CHANGES = polish_r7.apply_safe_fixes(doc)
    _lint_after = polish_r7.lint_document(doc)
    (OUT_DIR / "polish_r7.json").write_text(json.dumps({"before": polish_r7.summarize(_lint_before, []), "after": polish_r7.summarize(_lint_after, POLISH_CHANGES),
        "changes": POLISH_CHANGES, "issues_after": _lint_after}, ensure_ascii=False, indent=0), encoding="utf-8")
    log(f"POLISH issues_before={len(_lint_before)} safe_fix_runs={len(POLISH_CHANGES)} issues_after={len(_lint_after)}")
    polish_document(doc)
    doc.save(str(dest))
    patch_settings_update_fields(dest)
    elapsed_docx = time.time() - t0
    log(f"DOCX_SAVED {dest} bytes={dest.stat().st_size} elapsed={elapsed_docx:.1f}s att={att_counts}")
    # r5：图题断言（重复/不连续即抛错中止）
    cap_rep = audit_captions(dest)
    (OUT_DIR / "caption_audit.json").write_text(json.dumps({**cap_rep, "rows": CAPS.rows, "equip_classification": EQUIP_CLASS_LOG, "page_classification": PAGE_CLASS_LOG}, ensure_ascii=False, indent=0), encoding="utf-8")
    log(f"CAPTION_AUDIT {json.dumps({k: v for k, v in cap_rep.items()}, ensure_ascii=False)}")
    # r4：生成后逐行断言（不对应即抛错中止）
    from bid_r4_fixes import audit_docx_param_tables
    t_a = time.time()
    vj = audit_docx_param_tables(dest, DEVICES, cite_evidence, group_styles=QUOTE_GROUP_STYLES, judgement_index=MODEL_INDEX, row_splits=load_quote_row_splits(PROJECT))
    (OUT_DIR / "verdict_join_audit.json").write_text(json.dumps(vj, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"VERDICT_AUDIT rows={vj['rows_checked']} mismatch={vj['row_mismatch']} agree_v8={vj['docx_agree_v8']} rate={vj['rate']} dist={vj['docx_verdict_dist']} s={time.time()-t_a:.1f}")
    deskew_rows = [{**{k: x.get(k) for k in ("caption", "img")}, **DESKEW_LOG.get(x.get("img"), {})} for x in PIC_LOG]
    (OUT_DIR / "deskew_log.json").write_text(json.dumps(deskew_rows, ensure_ascii=False, indent=0), encoding="utf-8")

    if DRAFT_ONLY:
        meta = {"status": "draft", "docx": str(dest), "pdf": None, "devices": len(DEVICES),
                "tech_params": REQ["counts"]["tech_params"], "attachment_counts": att_counts,
                "evidence_selection": {k:selection_report[k] for k in ("status","pending_devices","conflicts")},
                "entity_attachment_chapters":entity_chapter_log,
                "entity_content_status":entity_status,"signature_locations":signature_locations,"layout_roles":layout_roles,
                "recognition_external": RECOGNITION_EXTERNAL, "business_content_confirmed": PROJECT.get("business_content_confirmed", False),
                "business_evidence_verification_status": PROJECT.get("business_evidence_verification_status", "pending_external_recognition"), "verdict_overlay": DECISION_SUMMARY,
                "api_cost_yuan": 0, "elapsed_total_s": round(time.time() - t0, 2)}
        (OUT_DIR / "build_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        log("DRAFT_SAVED：已生成待复核草稿，未执行PDF导出及页码验证")
        return meta

    from pdf_safe import open_pdf, footer_labels
    from check_layout import heading_pages_in_pdf
    pdf_path = OUT_DIR / "bid_from_template.pdf"
    stage = {"docx_build_s": round(elapsed_docx, 2)}

    def printed_pages():
        labs = footer_labels(pdf_path)
        return {l["page"]: (l["n"] if l["kind"] == "arabic" else None) for l in labs}, labs

    def heading_printed(hs):
        pdf = open_pdf(pdf_path)
        phys = heading_pages_in_pdf(pdf, hs)
        n_pages = pdf.page_count
        pdf.close()
        lab, _ = printed_pages()
        return {k: lab.get(v) for k, v in phys.items()}, phys, n_pages

    # 两遍目录：第 1 次转 PDF 取各标题「印刷页码」（页脚页码，非物理页序）写回目录，再转第 2 次核对；不一致则再写一遍
    # r8：分项报价表「证明材料页码范围」= 该设备 6.1 节证明图像题注（「图 N 6.1.{序号}-…」）所在页的印刷页码范围
    def device_page_ranges():
        import re as _re
        pdf = open_pdf(pdf_path)
        texts = list(pdf._texts)
        pdf.close()
        lab, _ = printed_pages()
        pages = {}
        for i, t in enumerate(texts, 1):
            for m in _re.finditer(r"图\s*\d+\s*6\s*\.\s*1\s*\.\s*(\d+)\s*-", t or ""):
                if lab.get(i) is not None:
                    pages.setdefault(int(m.group(1)), set()).add(lab[i])
        out = {}
        for seq, ps in pages.items():
            lo, hi = min(ps), max(ps)
            out[seq] = f"第{lo}页" if lo == hi else f"第{lo}–{hi}页"
        return out

    def write_page_ranges(rng):
        for table, groups in ((build._qtable, build._quote_groups), (build._proof_index, [(int(d["seq"]), row, row) for row,d in enumerate(DEVICES,1)])):
            headers = [cell.text.strip() for cell in table.rows[0].cells]
            if "证明材料页码范围" not in headers or "序号" not in headers:
                raise RuntimeError("设备表缺少序号或证明材料页码范围列")
            page_column = headers.index("证明材料页码范围")
            for seq, first, last in groups:
                cell = table.rows[first].cells[page_column]
                cell.text = ""
                paragraph = cell.paragraphs[0]
                if seq in rng:
                    add_run(paragraph, rng[seq], size=14, bold=False)
                else:
                    mark_pending(paragraph.add_run(), "【待填】")

    hs = collect_docx_headings(doc)
    passes = []
    build._page_ranges = None
    for pass_no in (1, 2, 3, 4, 5):
        t1 = time.time()
        convert_to_pdf(dest, pdf_path, timeout=1800)
        conv_s = time.time() - t1
        printed, phys, n_pages = heading_printed(hs)
        written = {e["text"]: e.get("page") for e in getattr(build, "_toc_entries", [])}
        match = sum(1 for h in hs if written.get(h["text"]) is not None and written.get(h["text"]) == printed.get(h["text"]))
        rng = device_page_ranges()
        rng_ok = build._page_ranges == rng
        passes.append({"pass": pass_no, "convert_s": round(conv_s, 2), "pages": n_pages,
                       "toc_written": len(written), "toc_match": match, "page_ranges_found": len(rng), "page_ranges_stable": rng_ok})
        log(f"TOC_PASS {passes[-1]}")
        if written and match == len(hs) and rng_ok:
            break
        entries = [{**h, "page": printed.get(h["text"])} for h in hs]
        build._toc_entries = entries
        write_populated_toc(doc, entries, set_font_fn=set_font)
        build._page_ranges = rng
        write_page_ranges(rng)
        doc.save(str(dest))
        patch_settings_update_fields(dest)
    if not (written and match == len(hs) and rng_ok):
        raise RuntimeError("PDF目录或证明材料页码回填在5遍内未收敛；保留到隔离运行目录供排查")
    stage["pdf_convert_passes"] = passes
    stage["pdf_total_s"] = round(sum(p["convert_s"] for p in passes), 2)
    # r6：JPEG 原字节直通（避免 LibreOffice 二次编码）+ 无损对象流打包
    if EMBED_Q > 0 and PDF_IMAGE_PASSTHROUGH:
        from bid_r6_fixes import passthrough_jpegs
        t_pt = time.time()
        stage["jpeg_passthrough"] = {**passthrough_jpegs(pdf_path, CACHE / "embed", log), "s": round(time.time() - t_pt, 2)}

    if not PDF_IMAGE_PASSTHROUGH:
        stage["jpeg_passthrough"] = {"enabled": False, "reason": "BID_PDF_IMAGE_PASSTHROUGH=0，使用LibreOffice导出图像"}
        log("JPEG_PASSTHROUGH_DISABLED：未进行PDF原JPEG字节回写")

    # 目录核对：解析 PDF 目录页（含续页）条目 vs 正文标题印刷页码
    from verify_toc import verify
    toc_verify = verify(pdf_path, out=OUT_DIR / "toc_verify.json")
    log(f"TOC_VERIFY {json.dumps({k: v for k, v in toc_verify.items() if k != 'rows'}, ensure_ascii=False)}")

    if toc_verify.get("n_toc") != len(hs) or toc_verify.get("n_match") != len(hs):
        raise RuntimeError("最终PDF目录验证失败")

    # d. 日期单点校验（DOCX 全文 + PDF 文字层）
    pdf = open_pdf(pdf_path)
    texts = list(pdf._texts)
    n_pages = pdf.page_count
    landscape = len(pdf.landscape_pages)
    pdf.close()
    date_rep = date_consistency_report(Document(str(dest)), texts, BID_DATE_SRC)
    (OUT_DIR / "date_check.json").write_text(json.dumps(date_rep, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"DATE_CHECK pass={date_rep['pass']} fields_docx={date_rep['docx_date_fields']} values={date_rep['docx_field_values']} pdf_pages={date_rep['pdf_field_pages']}")
    if not date_rep["pass"]:
        raise RuntimeError("最终DOCX/PDF投标日期校验失败")
    (OUT_DIR / "picture_fit.json").write_text(json.dumps(PIC_LOG, ensure_ascii=False, indent=1), encoding="utf-8")

    meta = {
        "round": "r10",
        "status": "draft" if DRAFT_MODE else "complete",
        "recognition_external": RECOGNITION_EXTERNAL,
        "business_content_confirmed": PROJECT.get("business_content_confirmed", False),
        "business_evidence_verification_status": PROJECT.get("business_evidence_verification_status", "pending_external_recognition"),
        "docx": str(dest),
        "pdf": str(pdf_path),
        "docx_bytes": dest.stat().st_size,
        "pdf_bytes": pdf_path.stat().st_size if pdf_path.is_file() else None,
        "pdf_pages": n_pages,
        "landscape_pages": landscape,
        "stage_s": stage,
        "elapsed_total_s": round(time.time() - t0, 2),
        "attachment_counts": att_counts,
        "evidence_selection": {k:selection_report[k] for k in ("status","pending_devices","conflicts")},
        "entity_attachment_chapters":entity_chapter_log,
        "entity_content_status":entity_status,"signature_locations":signature_locations,"layout_roles":layout_roles,
        "devices": len(DEVICES),
        "tech_params": REQ["counts"]["tech_params"],
        "star_params": REQ["counts"]["star_params"],
        "api_cost_yuan": 0,
        "bid_date": BID_DATE_SRC,
        "page_numbering": pgn_plan,
        "pictures": {"n": len(PIC_LOG), "max_w_cm": max((x["final_w_cm"] for x in PIC_LOG), default=None),
                     "min_w_cm": min((x["final_w_cm"] for x in PIC_LOG), default=None),
                     "text_w_cm": sorted({x["text_w_cm"] for x in PIC_LOG})},
        "toc_verify": {k: v for k, v in toc_verify.items() if k != "rows"},
        "date_check_pass": date_rep["pass"],
        "embed": {"dpi": EMBED_DPI, "jpeg_q": EMBED_Q},
        "page_class_changed": [x for x in PAGE_CLASS_LOG if x["page_kind"] != x["file_kind"]],
        "verdict_overlay": {k: v for k, v in DECISION_SUMMARY.items() if k in ("vocab_changed_to_无偏离", "pending_after", "dist_before", "dist_r7", "dist_r8", "dist_after", "by_rule", "v8_agree_before", "v8_agree_r7", "v8_agree_r8", "v8_agree_after", "r10_consistency")},
        "quote_page_ranges": getattr(build, "_page_ranges", None),
        "note": "项目配置驱动的待审核标书；所有条款保留，不按固定编号排除。外部识别模式不做OCR、旋转或内容重分类。未调用外部LLM/OCR API。",
        "verdict_audit": {k: v for k, v in vj.items() if k not in ("disagreements", "bad_rows")},
        "captions": cap_rep,
        "deskew": {"applied": sum(1 for r in deskew_rows if r.get("applied")), "n": len(deskew_rows)},
    }
    (OUT_DIR / "build_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"DONE {json.dumps(meta, ensure_ascii=False)}")
    return meta


if __name__ == "__main__":
    build()

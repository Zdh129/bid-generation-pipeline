#!/usr/bin/env python3
"""对每条技术参数做本机偏离判断：规则 + 数值比较 + 附件证据。

结论仅四类：响应 / 正偏离 / 负偏离 / 无证据待确认。不得一律写「响应」。
不调用外部 API。
"""
from __future__ import annotations

import json
import argparse
import copy
import hashlib
import math
import random
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from source_claims import attest_source_page
from nominal_capacity import compare_nominal_capacity
from mass_measurement_ranges import compare_mass_measurement_range,_parse as parse_mass_measurement_range
from technical_response import candidate_clauses, source_claim_receipt, normalized as response_norm, query_keys, complete_statement_in, negated_claim_context, source_only_limitations, sample_conditions, format_source_response, VerifiedOfferedColumnReceipt, configuration_receipt, quantity_item, measurement_subject, precision_qualifiers, link_adjacent_source_pages, page_chain_receipt, bind_document_scope_candidates

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
V8 = {"rows": []}  # 阳性对照仅在显式评估时读取，生成不依赖答案。
CORPUS_DIR = WORK / "att_corpus"
OUT = WORK / "deviation_judgements.json"

# --------------- corpus ---------------

def _verified_projection_page(document: dict, page: dict, base: dict) -> dict:
    """核原文件/物理页/pt列框/正文后，仅将已复核投标列交给技术规则。"""
    def invalid(reason):
        raise ValueError(f"verified_offered_projection《{document.get('file')}》第{page.get('page')}页：{reason}")

    projection = page.get('verified_offered_projection')
    if not isinstance(projection,dict):
        invalid('投影必须为对象，不允许裸列标志或空投影')
    if projection.get('verification_status') != 'auto_passed' or projection.get('needs_review') is not False:
        invalid('投标列投影尚未完成明确复核')
    if page.get('verification_status') not in {'auto_passed','human_verified','verified','approved'} or page.get('needs_review') is not False:
        invalid('承载投影的原页正文未核验')
    text = projection.get('text')
    if not isinstance(text,str) or not text.strip() or not isinstance(page.get('text'),str) or text not in page['text']:
        invalid('投影正文必须是已核验原页正文中的非空连续原段')
    text_sha = hashlib.sha256(text.encode('utf-8')).hexdigest()
    if projection.get('text_sha256') != text_sha:
        invalid('投影正文text_sha256不一致')
    number = projection.get('page')
    if type(number) is not int or number < 1 or number != page.get('page') or type(page.get('page')) is not int:
        invalid('物理页号不一致或不是正整数')
    path = Path(str(document.get('path') or ''))
    if not path.is_file() or path.suffix.lower() != '.pdf':
        invalid('当前投影必须绑定存在的原PDF，不能代入转换副本')
    with path.open('rb') as stream:
        actual_sha = hashlib.file_digest(stream,'sha256').hexdigest()
    if (projection.get('source_sha256') != actual_sha or document.get('source_sha256') != actual_sha
            or page.get('source_sha256',actual_sha) != actual_sha):
        invalid('原PDF source_sha256已变化或未绑定')
    try:
        import fitz
    except ImportError as exc:
        raise RuntimeError('投标列投影需PyMuPDF核对原PDF物理页与尺寸，不能跳过') from exc
    with fitz.open(path) as pdf:
        if number > len(pdf):
            invalid('物理页超出原PDF页数')
        rect = pdf[number-1].rect
        width,height = float(rect.width),float(rect.height)
    for key,actual in (('width',width),('height',height)):
        supplied = page.get(key)
        if isinstance(supplied,bool) or not isinstance(supplied,(int,float)) or not math.isfinite(supplied) or abs(supplied-actual) > 0.5:
            invalid(f'原页{key}不是当前PDF page.rect的pt尺寸')

    def bbox(key):
        value = projection.get(key)
        if not isinstance(value,(list,tuple)) or len(value) != 4 or any(
            isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in value):
            invalid(f'{key}须为4个有限pt数值')
        x0,y0,x1,y1 = [float(v) for v in value]
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            invalid(f'{key}越过原PDF页或为空')
        return [x0,y0,x1,y1]

    header,body = bbox('header_bbox'),bbox('body_bbox')
    header_text = projection.get('header_text')
    if re.sub(r'\s+','',unicodedata.normalize('NFKC',str(header_text or ''))) != '投标设备(技术)参数':
        invalid('表头未明确绑定投标设备（技术）参数列')
    if abs(header[0]-body[0]) > 2 or abs(header[2]-body[2]) > 2 or body[1] < header[3]-0.5:
        invalid('正文与投标列表头cell不对齐或不是其下方正文')
    proof = {'protocol':'verified_offered_projection_v1','file':base['file'],'source_path':base['source_path'],
             'source_sha256':actual_sha,'page':number,'page_width_pt':width,'page_height_pt':height,
             'text':text,'text_sha256':text_sha,'verified_page_text_sha256':hashlib.sha256(page['text'].encode('utf-8')).hexdigest(),
             'header_text':header_text,'header_bbox':header,'body_bbox':body,'bbox_unit':'pt',
             'verification_status':'auto_passed','needs_review':False,
             'checks':['original_pdf_sha256','physical_page_rect_pt','same_column_geometry','text_sha256','continuous_verified_page_text'],
             'content_review_basis':'upstream_auto_passed_page_and_projection; content/header location reviewed externally'}
    receipt = VerifiedOfferedColumnReceipt(json.dumps(proof,ensure_ascii=False,sort_keys=True,separators=(',',':')))
    return {**base,'text':text,'offered_column':True,'source_column':'offered','source_bbox':body,
            'source_bbox_unit':'pt','source_bbox_basis':'verified_offered_column_body',
            'source_header_text':header_text,'source_header_bbox':header,
            'verification_status':'auto_passed','needs_review':False,
            '_verified_offered_column_receipt':receipt}

def load_corpus(corpus_dir: Path | None = None, *, source_fact_packs=None, inventory_source_fact_packs=None) -> dict[int, list[dict]]:
    by: dict[int, list[dict]] = defaultdict(list)
    for p in sorted((corpus_dir or CORPUS_DIR).glob("eq*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        seq = d.get("seq")
        if not seq:
            continue
        for pg in d.get("page_texts") or []:
            base = {"file":d.get('file'),"kind":d.get('kind'),"page":pg.get('page'),
                    "source":pg.get('source') or ('rapidocr' if d.get('ocr_applied') else 'text'),
                    "source_sha256":d.get('source_sha256'),"source_file":d.get('source_file') or d.get('path'),
                    "source_path":d.get('path'),'verification_status':pg.get('verification_status'),
                    'needs_review':pg.get('needs_review'),'device_seq':seq}
            for role_key in ('offered_column','source_column'):
                if role_key in pg:
                    base[role_key] = pg[role_key]  # 未附核验凭证的裸角色标志仍会被候选守门拒绝。
            projected = _verified_projection_page(d,pg,base) if 'verified_offered_projection' in pg else None
            if pg.get("verification_status") in {"rejected", "needs_review", "unverified"} or pg.get("needs_review"):
                continue
            text = pg.get("text") or ""
            if not re.sub(r"\s+", "", text):
                continue
            source_page = {**base,"text":text,**({'_projection_source_page':True} if projected else {})}
            # 本地原文件/SHA/明确已核页才能签发新字段投影的运行时收据。
            # 旧条款仍可使用原有来源路径；新receipt失败时不得降为裸布尔批准。
            try:
                source_page = attest_source_page(source_page)
            except (ValueError, OSError):
                pass
            by[seq].append(source_page)
            if projected:
                by[seq].append(projected)
    linked=defaultdict(list,{seq:link_adjacent_source_pages(pages,seq) for seq,pages in by.items()})
    from reviewed_source_facts import attach_reviewed_source_facts
    linked=attach_reviewed_source_facts(ROOT,linked,source_fact_packs)
    from inventory_source_facts import attach_inventory_source_facts
    return defaultdict(list,attach_inventory_source_facts(ROOT,linked,inventory_source_fact_packs))


def norm(s: str) -> str:
    s = s or ""
    s = s.replace("０", "0").replace("１", "1").replace("２", "2").replace("３", "3")
    s = s.replace("４", "4").replace("５", "5").replace("６", "6").replace("７", "7")
    s = s.replace("８", "8").replace("９", "9")
    s = s.replace("％", "%").replace("～", "-").replace("—", "-").replace("–", "-")
    s = s.replace("≦", "≤").replace("≧", "≥").replace("≤", "≤").replace("≥", "≥")
    s = s.replace("μ", "u").replace("μ", "u")
    s = re.sub(r"\s+", "", s)
    return s.lower()


# --------------- numbers / evidence ---------------

NUM = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"

OCR_FIXES = (
    ("秤量", "称量"),
    ("土", "±"),
    ("睿积", "容积"),
    ("大平", "天平"),
    ("μ1", "μl"),
    ("u1", "μl"),
    ("Ⅲg", "mg"),
    ("Ⅲ", "mg"),
    ("网客", "网络"),
)

def ocr_fix(s: str) -> str:
    for a, b in OCR_FIXES:
        s = s.replace(a, b)
    for a, b in (("－", "-"), ("−", "-"), ("–", "-"), ("—", "-"), ("～", "-")):
        s = s.replace(a, b)
    s = s.replace('˚C','°C')
    # RT+10_300℃ / RT+10, 300℃ → RT+10-300℃
    s = re.sub(r"(RT\s*\+\s*\d+)\s*[_ ,，]\s*(\d+(?:\.\d+)?\s*(?:℃|°C))", r"\1-\2", s, flags=re.I)
    s = re.sub(r"(?<=\d)\s*(?:\.{2,3}|…)\s*(?=[-+]?\d)", "-", s)
    return s


def to_float(s: str) -> float | None:
    s = s.replace(",", "").replace(" ", "")
    try:
        return float(s)
    except ValueError:
        return None


KNOWN_UNITS = {
    "g", "mg", "kg", "ml", "l", "ul", "w", "kw", "v", "hz", "c",
    "mm", "cm", "nm", "bar", "psi", "mpa", "kpa", "l/min", "ml/min",
    "ppm", "lx", "ntu", "abs", "ph", "%", "s", "min", "h", "kn", "n",
    "wei", "rpm", "brix", "mv", "m3", "个", "组", "通道/s",
}


def unit_norm(u: str) -> str:
    u = (u or "").strip()
    u = re.sub(r'^通道\s*/\s*[sS]$', '通道/s', u)
    if u in {'MV','MW','MA','Mg','Ml','ML','Mm','mPa'}:
        return u  # 物理前缀大小写不同，不能压成mV/mg/ml/mm/MPa；未支持换算时待证。
    u = u.lower()
    u = u.replace("μ", "u").replace("µ", "u").replace("％", "%")
    u = u.rstrip("/;；,，")
    aliases = {
        "毫升": "ml", "ml": "ml", "ul": "ul", "μl": "ul",
        "l": "l", "g": "g", "mg": "mg", "kg": "kg",
        "w": "w", "kw": "kw", "v": "v", "vdc": "v", "vac": "v", "dc": "v",
        "hz": "hz", "mv": "mv", "millivolt": "mv",
        "℃": "c", "°c": "c", "c": "c",
        "mm": "mm", "cm": "cm", "nm": "nm",
        "bar": "bar", "psi": "psi", "mv": "mv", "milli volt": "mv", "mpa": "mpa", "kpa": "kpa",
        "l/min": "l/min", "ml/min": "ml/min", "cc/min": "ml/min",
        "ppm": "ppm", "lx": "lx", "ntu": "ntu", "abs": "abs",
        "ph": "ph", "%": "%", "s": "s", "min": "min", "h": "h",
        "kn": "kn", "n": "n", "位": "wei", "wei": "wei",
        "rpm": "rpm", "brix": "brix", "brix%": "brix",
        "m³": "m3", "m3": "m3", "立方米": "m3", "秒": "s", "个": "个", "组": "组",
    }
    return aliases.get(u, u)


def units_compatible(u1: str, u2: str) -> bool:
    a, b = unit_norm(u1), unit_norm(u2)
    if not a or not b:
        return False
    if a not in KNOWN_UNITS or b not in KNOWN_UNITS:
        return False
    SYN = [
        {"真空度", "最大真空度", "极限真空度", "真空压力"},
        {"量程", "称量", "称量范围", "称量值", "最大称量", "最大称量值"},
        {"流量", "出口流量", "最大流量"},
        {"温度范围", "使用温度范围", "控温范围", "工作温度"},
        {"测量范围", "测定范围", "电位测量范围"},
    ]
    if a == b:
        return True
    for g in SYN:
        if any(s in a for s in g) and any(s in b for s in g):
            return True
    families = [
        {"l", "ml"},
        {"l/min", "ml/min"},
        {"w", "kw"},
    ]
    return any(a in f and b in f for f in families)


def convert(v: float, src: str, dst: str) -> float:
    s, d = unit_norm(src), unit_norm(dst)
    if s == d:
        return v
    vol = {("ml", "l"): 0.001, ("l", "ml"): 1000}
    flow = {("ml/min", "l/min"): 0.001, ("l/min", "ml/min"): 1000}
    power = {("w", "kw"): 0.001, ("kw", "w"): 1000}
    for table in (vol, flow, power):
        if (s, d) in table:
            return v * table[(s, d)]
    return v


def _label_before(text: str, pos: int) -> str:
    pre = text[max(0, pos - 60):pos]
    pre = pre.rstrip("≤≥<>±:：= \t")
    pre = pre.rstrip("为")
    electrochemical=re.search(r'(分辨率|精度|准确度)\s*[:：]\s*(?:pH|mV)\s*$',pre)
    if electrochemical:
        return electrochemical[1]
    # 同一字段内并联/串联两个范围都属于真空压力，不以模式名称另立物理量。
    recent = re.split(r"[;；。\n]", pre)[-1]
    vacuum = list(re.finditer(r"(最大真空度|极限真空度|真空压力|真空度)\s*[:：]", recent))
    if vacuum:
        return vacuum[-1].group(1)
    temperatures = list(re.finditer(r"(参比温度|校准温度|温度补偿|环境温度|工作环境温度)\s*[:：]", recent))
    if temperatures:
        return temperatures[-1].group(1)
    repeatability = re.search(r'(重复性|重现性)(?:\s*[（(]\s*s\.?d\.?\s*[)）])?\s*'
                              r'[（(]?\s*(?:样品(?:量|质量|重量)?\s*)?\d+(?:\.\d+)?\s*'
                              r'(?:mg|kg|g)\s*(?:样品)?\s*[)）]?\s*$',pre,re.I)
    if repeatability:
        return repeatability.group(1)  # 样品质量是条件；其后的百分比仍属于重复性指标。
    # 取最近的中文键名
    m = re.search(r"([\u4e00-\u9fff]{2,8}|[A-Za-z]{2,12})\s*[:：]?\s*$", pre)
    if m:
        return m.group(1)
    keys = ("分辨率", "准确度", "重复性", "线性误差", "称量值", "称量", "可读性", "样品位",
            "滴定杯", "流量", "纯度", "露点", "压力", "容积", "容量", "波动", "精度",
            "电源", "电压", "尺寸", "位移", "频率")
    for k in keys:
        if k in pre:
            return k
    return ""


def extract_constraints(text: str) -> list[dict]:
    raw = ocr_fix(text)
    t = raw.replace("≦", "≤").replace("≧", "≥").replace("＜", "<").replace("＞", ">")
    t = t.replace("−", "-").replace("–", "-").replace("—", "-")
    t = t.replace("不小于", "≥").replace("不低于", "≥").replace("不少于", "≥").replace("至少覆盖", "≥").replace("至少", "≥")
    t = t.replace("不超过", "≤").replace("不高于", "≤").replace("不大于", "≤")
    t = t.replace("少于", "<")
    t = re.sub(r"(露点\s*)低至", r"\1≤", t)
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    t = re.sub(r"(\d)\s+\.(\d)", r"\1.\2", t)  # "0 .005Abs" -> 0.005Abs
    cons: list[dict] = []
    occupied = [False] * (len(t) + 1)

    def mark(a, b):
        for i in range(max(0, a), min(len(occupied), b)):
            occupied[i] = True

    def overlaps(a, b):
        return any(occupied[i] for i in range(max(0, a), min(len(occupied), b)))

    def add(d, a, b):
        if overlaps(a, b):
            return
        d["label"] = _label_before(t, a)
        line_prefix=t[t.rfind('\n',0,a)+1:a]
        subject=measurement_subject(line_prefix)
        crossed=re.search(r'\n[ \t]*([A-Za-z][A-Za-z0-9/]*|个|组|秒|毫升)$',t[a:b])
        if crossed and re.match(r'[ \t]*[:：]',t[b:]):
            d['unit']='';d['discarded_next_field_unit']=crossed[1]
        if not d.get('unit') and subject in {'ph','mv'}:
            d['unit']=subject  # 只继承本行明确写出的测量对象；不会借下一行单位。
        if d.get("unit") in ("个", "组"):
            noun = re.match(r"\s*([\u4e00-\u9fff]{1,18})", t[b:])
            d["count_kind"] = noun.group(1) if noun else ""
        d["pos"] = a
        cons.append(d)
        mark(a, b)

    # 分辨率的明确离散选值是一个完整约束，不是分数，也不能只读最后的0.1。
    for m in re.finditer(r'(?:pH[ \t]*)?分辨率[ \t]*[:：]?[ \t]*(?:pH[ \t]*)?'
                         r'(?P<values>\d+(?:\.\d+)?(?:[ \t]*/[ \t]*\d+(?:\.\d+)?)+)[ \t]*(?P<unit>pH|mV)?',t):
        subject=measurement_subject(t[t.rfind('\n',0,m.start())+1:m.end()])
        unit=unit_norm(m['unit'] or subject or '')
        if unit not in {'ph','mv'}:continue
        start,end=m.span('values')
        add({'op':'value_set','values':[float(v.strip()) for v in m['values'].split('/')],
             'unit':unit,'span':m[0]},start,m.end())

    # 体积上标是单位的一部分，不能把 m³ 截成未知的 m 或孤立的 3。
    for m in re.finditer(rf"(≥|≤|>|<|±)?\s*({NUM})\s*(m³|m3|立方米)(?![A-Za-z\d])", t, flags=re.I):
        add({"op": m.group(1) or "value", "value": float(m.group(2)), "unit": "m3", "span": m.group(0)}, m.start(), m.end())

    # 外形尺寸 600×700×1500mm
    for m in re.finditer(r"((?:大于|小于|不小于|≥|>)?)?\s*(\d+(?:\.\d+)?)\s*[×xX*]\s*(\d+(?:\.\d+)?)\s*[×xX*]\s*(\d+(?:\.\d+)?)\s*(mm|cm|m)?", t):
        dims = [float(m.group(2)), float(m.group(3)), float(m.group(4))]
        how = m.group(1) or ""
        op = "dim_gt" if how in ("大于", ">", "≥", "不小于") else "dim"
        add({"op": op, "dims": dims, "unit": unit_norm(m.group(5) or "mm"), "span": m.group(0)}, m.start(), m.end())

    # 带符号区间，必须一端有正负号，避免吞掉 1-40％、0-12000LX
    for m in re.finditer(r"([+-]\d+(?:\.\d+)?)[ \t]*[-~～至到][ \t]*[+]?(-?\d+(?:\.\d+)?)[ \t]*(mV|mv|V|℃|°C|C|LX|lx|％|%)?", t):
        a, b = to_float(m.group(1)), to_float(m.group(2))
        if a is None or b is None:
            continue
        unit = unit_norm(m.group(3) or "")
        trail = t[m.end():m.end()+3]
        if "mV" in m.group(0) or "mv" in m.group(0).lower() or trail.lower().startswith("mv"):
            unit = "mv"
        elif trail.lower().startswith("ph") or "pH" in trail:
            unit = "ph"
        add({"op": "range", "lo": min(a, b), "hi": max(a, b), "unit": unit, "span": m.group(0)+trail[:2]}, m.start(), m.end())

    # RT+10-300℃
    for m in re.finditer(r"RT\s*\+\s*(\d+(?:\.\d+)?)\s*[-~～至到]\s*(\d+(?:\.\d+)?)\s*(?:℃|°C)", t, flags=re.I):
        a, b = to_float(m.group(1)), to_float(m.group(2))
        if a is not None and b is not None:
            add({"op": "range", "lo": min(a, b), "hi": max(a, b), "unit": "c", "span": m.group(0)}, m.start(), m.end())

    # 0℃-60℃
    for m in re.finditer(r"([-+]?\d+(?:\.\d+)?)\s*(?:℃|°C)\s*[-~～至到]\s*([-+]?\d+(?:\.\d+)?)\s*(?:℃|°C)?", t):
        a, b = to_float(m.group(1)), to_float(m.group(2))
        if a is not None and b is not None:
            add({"op": "range", "lo": min(a, b), "hi": max(a, b), "unit": "c", "span": m.group(0)}, m.start(), m.end())

    # 0.1 g - 200 g（单位夹在中间）
    for m in re.finditer(rf"({NUM})\s*(g|mg|kg|ml|l|mm|cm|nm|℃|°C)\s*[-~～至到]\s*({NUM})\s*(g|mg|kg|ml|l|mm|cm|nm|℃|°C)", t, flags=re.I):
        a, b = to_float(m.group(1)), to_float(m.group(3))
        u1, u2 = unit_norm(m.group(2)), unit_norm(m.group(4))
        if a is None or b is None:
            continue
        # 同一表达式内允许 mg↔g 等换算（全局 units_compatible 仍禁止跨条款用 mg 去比 g）
        intra = {("mg","g"): 0.001, ("g","mg"): 1000, ("kg","g"): 1000, ("g","kg"): 0.001,
                 ("ml","l"): 0.001, ("l","ml"): 1000, ("cm","mm"): 10, ("mm","cm"): 0.1}
        if u1 != u2 and u1 and u2:
            if (u1, u2) in intra:
                a = a * intra[(u1, u2)]
                u1 = u2
            elif not units_compatible(u1, u2):
                continue
        add({"op": "range", "lo": min(a, b), "hi": max(a, b), "unit": u1 or u2, "span": m.group(0)}, m.start(), m.end())

    # 普通区间 15-100psi / 100-240 V（避免把 100-240 的后半当成 -240）
    for m in re.finditer(rf"({NUM})\s*[-~～至到]\s*({NUM})\s*([%％°℃A-Za-zμµΩ/]+|毫升|位|秒|个|组|通道\s*/\s*[sS])?", t):
        a, b = to_float(m.group(1)), to_float(m.group(2))
        if a is None or b is None:
            continue
        unit = unit_norm(m.group(3) or "")
        trail = t[m.end():m.end()+4]
        if not unit:
            if trail.lower().startswith("lx") or m.group(0).lower().endswith("lx"):
                unit = "lx"
            elif trail.startswith(("%", "％")) or m.group(0).endswith(("%", "％")):
                unit = "%"
        add({"op": "range", "lo": min(a, b), "hi": max(a, b), "unit": unit, "span": m.group(0)+trail[:2]}, m.start(), m.end()+(2 if unit in ("lx","%") and not m.group(3) else 0))

    for m in re.finditer(rf"(≥|≤|>|<|±)\s*({NUM})\s*([%％°℃A-Za-zμµΩ/]+|毫升|位|秒|个|组|通道\s*/\s*[sS])?", t):
        v = to_float(m.group(2))
        if v is None:
            continue
        add({"op": m.group(1), "value": v, "unit": unit_norm(m.group(3) or ""), "span": m.group(0)}, m.start(), m.end())

    # 裸数值+单位（白名单单位），不与已占用区间重叠
    for m in re.finditer(rf"({NUM})\s*([A-Za-zμµΩ℃°/%]{{1,8}}|毫升|位|秒|个|组|通道\s*/\s*[sS])", t):
        raw_n = m.group(1)
        # 跳过 003pH 这类被截断的前导零片段（本应是 0.003pH）
        if re.match(r"^0\d", raw_n):
            continue
        v = to_float(raw_n)
        unit = unit_norm(m.group(2))
        if v is None or unit not in KNOWN_UNITS:
            continue
        add({"op": "value", "value": v, "unit": unit, "span": m.group(0)}, m.start(), m.end())

    # 样品位 64位 / 64 位
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*位", t):
        v = to_float(m.group(1))
        if v is not None:
            add({"op": "value", "value": v, "unit": "wei", "span": m.group(0), "label": "样品位"}, m.start(), m.end())

    conditions = sample_conditions(t)
    mass_scale = {'mg':0.001,'g':1,'kg':1000}
    return [constraint for constraint in cons if not (
        constraint.get('op') == 'value' and constraint.get('unit') in mass_scale
        and constraint['value'] * mass_scale[constraint['unit']] in conditions
        and any(word in constraint.get('label','') for word in ('样品','重复性','重现性','sd')))]


def leading_keys(param_text: str) -> list[str]:
    t = ocr_fix(param_text)
    keys = []
    m = re.match(r"^(?:★)?\s*(?:[\d.]+[、.．]\s*)?([^：:]{1,16})[：:]", t)
    if m:
        keys.append(m.group(1).strip())
    for k in (
        "功率消耗", "最大称量值", "最大称量", "样品位", "滴定杯体积", "氢气流量",
        "示例流量A", "出口流量", "示例容积", "使用温度范围", "空载最低温度",
        "温度稳定性", "光照强度", "显示精度", "测量范围", "工作温度范围",
        "重复性", "线性误差", "稳定性", "分辨率", "准确度", "精度", "流量", "容积", "容量",
        "露点", "输出压力", "排污阀", "干燥机", "真空度", "真空压力", "最大压力", "转速",
        "外形尺寸", "电源要求",
    ):
        if k in t:
            keys.append(k)
    seen, out = set(), []
    for k in keys:
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out or keywords(t)[:3]


def local_windows(param_text: str, pages: list[dict], width=180) -> list[dict]:
    """只截取本条款窗口，不把上一编号条款的数字带进来。"""
    keys = leading_keys(param_text)
    syn = list(keys)
    for k in keys:
        if "称量" in k:
            syn.append(k.replace("称量", "秤量"))
    hits = []
    item_m = re.match(r"^(?:★)?\s*(\d+(?:\.\d+)?)[、.．]", param_text.strip())
    item_no = item_m.group(1) if item_m else None

    def clip_from(raw: str, start: int) -> str:
        # 向前最多 16 字保留「变压吸附」等修饰，但不跨过上一条编号
        a = max(0, start - 16)
        head = raw[a:start]
        prev = None
        for mm in re.finditer(r"★?\s*\d+[、.．]", head):
            prev = mm.end()
        if prev is not None:
            a = a + prev
        tail = raw[start:]
        nxt = re.search(r"(?:\n|。|；)\s*★?\s*\d+[、.．]", tail[2:] if len(tail) > 2 else "")
        end = start + 2 + nxt.start() if nxt else min(len(raw), start + width)
        return raw[a:end]

    for pg in pages:
        raw = ocr_fix(pg["text"])
        positions = []
        key_hits = []
        for k in syn:
            pos = 0
            while True:
                i = raw.find(k, pos)
                if i < 0:
                    break
                key_hits.append(i)
                pos = i + max(len(k), 1)
        if key_hits:
            # 招标序号与确认函序号常不一致，有键名时不要用「4、」去切到邻项
            positions.extend(key_hits)
        elif item_no:
            for mm in re.finditer(rf"★?\s*{re.escape(item_no)}\s*[、.．]", raw):
                positions.append(mm.start())
        # 去重、排序
        used = set()
        for i in sorted(positions):
            keyp = (pg.get("file"), pg.get("page"), i)
            if keyp in used:
                continue
            used.add(keyp)
            win = clip_from(raw, i)
            if len(re.sub(r"\s+", "", win)) < 2:
                continue
            hits.append({**pg, "text": win, "anchor_pos": i})
    return hits


def _labels_similar(a: str | None, b: str | None) -> bool:
    a = (a or "").strip()
    b = (b or "").strip()
    if not a or not b:
        return False
    a = re.sub(r"[为：:]+$", "", a)
    b = re.sub(r"[为：:]+$", "", b)
    if any(word in a+b for word in ('储存','存储')):
        def storage_label(label):
            return re.sub(r'^测定','',label.replace('储存','存储'))
        aa,bb=storage_label(a),storage_label(b)
        if aa.endswith('存储') and bb.endswith('存储'):
            return aa==bb  # 方法/结果/参比值三个对象不能因同为数量而互配。
    if ("空压机" in a) != ("空压机" in b):
        return False
    if ("真空" in a) != ("真空" in b):
        return False
    SYN = [
        {"真空度", "最大真空度", "极限真空度", "真空压力"},
        {"量程", "称量", "称量范围", "称量值", "最大称量", "最大称量值"},
        {"流量", "出口流量", "最大流量"},
        {"温度范围", "使用温度范围", "控温范围", "工作温度"},
        {"测量范围", "测定范围", "电位测量范围", "水分"},
    ]
    if a == b:
        return True
    for g in SYN:
        if any(s in a for s in g) and any(s in b for s in g):
            return True
    dist = ("环境", "工作", "存放", "存储", "室温", "参比", "校准", "补偿", "屏幕", "电源", "输出", "输入", "出口", "入口", "外形", "外观")
    da, db = {d for d in dist if d in a}, {d for d in dist if d in b}
    if da != db:
        # fall through to core compare only if no distinguishing prefixes
        pass
    elif a in b or b in a:
        return True
    def core(s: str) -> str:
        return re.sub(r"(温度|使用|测定|测量|波长|光度|最大|最小|额定|典型|电位)", "", s)
    ca, cb = core(a), core(b)
    if ca and cb and (ca == cb or ca in cb or cb in ca):
        # 环境温度 vs 温度 等：前缀改变量的含义则不算相近
        dist = ("环境", "工作", "存放", "存储", "室温", "参比", "校准", "补偿", "屏幕", "电源", "输出", "输入", "出口", "入口", "外形", "外观")
        da, db = {d for d in dist if d in a}, {d for d in dist if d in b}
        if da != db:
            return False
        return True
    return False


def _clause_scope_conflict(requirement: str, offered: str) -> bool:
    """同种首指标的明确不同对象不能互借后续压力、纯度、露点数值。"""
    left, right = extract_constraints(requirement), extract_constraints(offered)
    if not left or not right:
        return False
    a = min(left,key=lambda value:value['pos']).get('label') or ''
    b = min(right,key=lambda value:value['pos']).get('label') or ''
    for metric in ('流量','纯度','露点','压力'):
        if a.endswith(metric) and b.endswith(metric):
            def subject(label):
                return re.sub(r'^(?:(?:最大|最小|额定|典型|最高|最低|输出|输入|出口|入口))+','',label[:-len(metric)])
            sa,sb = subject(a),subject(b)
            return bool(sa and sb and sa not in sb and sb not in sa)
    return False


def _pair_offered(r, oc, used: set) -> tuple[dict | None, str]:
    cands = []
    for i, o in enumerate(oc):
        if i in used:
            continue
        if r["op"] in ("dim", "dim_gt"):
            if o.get("op") in ("dim", "dim_gt") and units_compatible(r.get("unit") or "mm", o.get("unit") or "mm"):
                cands.append((i, o, 3))
            continue
        if (r['op']=='value_set') != (o.get('op')=='value_set'):
            continue
        if not units_compatible(r.get("unit"), o.get("unit")):
            continue
        if r.get("unit") in ("个", "组") and r.get("count_kind") != o.get("count_kind"):
            continue  # 测量数据、色度参比值等不能只因“个”相同就互相代证。
        if r.get("label") and o.get("label") and not _labels_similar(r['label'],o['label']):
            continue
        # 区间对裸值、公差对公差：必须标签相近，避免邻项串比
        if r["op"] == "range" and o.get("op") == "±":
            continue
        if r["op"] == "range" and o.get("op") == "range" and r.get("label") and o.get("label") and not _labels_similar(r.get("label"), o.get("label")):
            continue
        if r["op"] == "range" and o.get("op") == "value" and not _labels_similar(r.get("label"), o.get("label")):
            continue
        if r["op"] == "range" and o.get("op") == "range":
            score_bonus_range = 4
        else:
            score_bonus_range = 0
        if r["op"] == "±" and o.get("label") and r.get("label") and not _labels_similar(r.get("label"), o.get("label")):
            continue
        if r['op'] == '±' and r.get('label') and not o.get('label'):
            continue  # 未识别字段的温度端点，不能当作另一字段的公差。
        score = 1
        if _labels_similar(r.get("label"), o.get("label")):
            score += 5
        if r.get("label") and o.get("label") and r["label"] == o["label"]:
            score += 1
        if r["op"] == o.get("op"):
            score += 2
        if r["op"] in ("≥", ">", "≤", "<") and o.get("op") in {r["op"], "value", "≥", "≤"}:
            score += 1
        if r["op"] == "range" and o.get("op") == "range":
            score += 1 + score_bonus_range
        if r["op"] == "±" and o.get("op") in {"±", "value"}:
            score += 1
        cands.append((i, o, score))
    if not cands:
        return None, ""
    # 标签一致优先；再按分数；避免抢用明显更远的数值
    def distance(candidate):
        value = candidate.get('value')
        if value is None:
            value = candidate.get('hi') if r.get('op') in ('≥','>') else candidate.get('lo')
        return abs((value or 0)-(r.get('value') if r.get('value') is not None else r.get('lo',0)))
    cands.sort(key=lambda x:(-x[2],distance(x[1])))
    # 若最高分中有标签匹配，只用它们
    top = cands[0][2]
    cands = [c for c in cands if c[2] == top or (r.get("label") and c[1].get("label") == r["label"])]
    i, o, sc = cands[0]
    used.add(i)
    how = "同标签" if r.get("label") and r.get("label") == o.get("label") else "同单位配对"
    return o, how


def compare_numeric(req_text: str, offered_text: str) -> tuple[str | None, str]:
    nominal=compare_nominal_capacity(req_text,offered_text)
    if nominal[0] is not None:return nominal
    mass_range=compare_mass_measurement_range(req_text,offered_text)
    if mass_range[0] is not None:return mass_range
    if isinstance(req_text,str) and parse_mass_measurement_range(req_text) is not None:
        return None,'完整质量范围请求只接受同对象的闭合质量范围；未证单位或独立标量不走旧数值路径'
    if precision_qualifiers(req_text)-precision_qualifiers(offered_text):
        return None,'来源未明确同一对象精度/误差的相对或绝对限定，不能从一般精度外推'
    primary = extract_constraints(req_text)
    oc = extract_constraints(offered_text)
    if not primary or not oc:
        return None, "无足够数值约束"
    notes = []
    verdicts = []
    used: set[int] = set()
    matched = 0

    for r in primary:
        if r['op']=='value_set':
            o,how=_pair_offered(r,oc,used)
            if not o:continue
            matched+=1
            if set(o['values'])==set(r['values']):
                verdicts.append('响应');notes.append(f"明确分辨率选值集合{o['values']}完整一致")
            else:
                # 多/少选项的优劣含义依本条文本，未证明完整同集时保留待确认。
                matched-=1;notes.append('分辨率选值集合不完整或不同')
            continue
        if r["op"] in ("dim", "dim_gt"):
            o, how = _pair_offered(r, oc, used)
            if not o or "dims" not in o:
                continue
            matched += 1
            rd, od = list(r["dims"]), list(o["dims"])
            # 按大小排序后逐项比，避免长宽顺序不同
            rd_s, od_s = sorted(rd), sorted(od)
            # 「大于 A×B×C」要求投标三维均不小于，且对应排序后每一维 ≥
            worse = any(a < b - 1e-6 for a, b in zip(od_s, rd_s))
            better = all(a + 1e-6 >= b for a, b in zip(od_s, rd_s)) and any(a > b + 1e-6 for a, b in zip(od_s, rd_s))
            if worse:
                verdicts.append("负偏离")
                notes.append(f"外形尺寸{od}未满足{rd}")
            elif better:
                verdicts.append("正偏离")
                notes.append(f"外形尺寸{od}优于{rd}")
            else:
                verdicts.append("响应")
                notes.append(f"外形尺寸{od}符合{rd}")
            continue

        o, how = _pair_offered(r, oc, used)
        if not o:
            continue
        if r["op"] == "range" and o["op"] == "range":
            matched += 1
            if o["lo"] <= r["lo"] + 1e-9 and o["hi"] >= r["hi"] - 1e-9:
                if o["lo"] < r["lo"] - 1e-9 or o["hi"] > r["hi"] + 1e-9:
                    verdicts.append("正偏离")
                    notes.append(f"范围{o['lo']}-{o['hi']}覆盖并宽于要求{r['lo']}-{r['hi']}{r.get('unit')}")
                else:
                    verdicts.append("响应")
                    notes.append(f"范围一致{r['lo']}-{r['hi']}{r.get('unit')}")
            elif o["lo"] > r["lo"] + 1e-6 or o["hi"] < r["hi"] - 1e-6:
                verdicts.append("负偏离")
                notes.append(f"范围{o['lo']}-{o['hi']}未覆盖要求{r['lo']}-{r['hi']}{r.get('unit')}")
            continue
        if r["op"] == "range" and o.get("value") is not None:
            notes.append("单个投标值不足以证明覆盖要求的完整范围")
            continue
        if r["op"] == "±":
            ov = o.get("value")
            if ov is None:
                continue
            ov = convert(ov, o.get("unit") or r.get("unit"), r.get("unit") or o.get("unit"))
            matched += 1
            if abs(ov - r["value"]) <= max(1e-12, 1e-12 * abs(r["value"])):
                verdicts.append("响应")
                notes.append(f"±{r['value']}{r.get('unit')}一致")
            elif ov < r["value"] - 1e-12:
                verdicts.append("正偏离")
                notes.append(f"公差更严：要求±{r['value']}{r.get('unit')}，投标±{ov}")
            else:
                verdicts.append("负偏离")
                notes.append(f"公差更松：要求±{r['value']}{r.get('unit')}，投标±{ov}")
            continue
        rv = r.get("value")
        if rv is None:
            continue
        if o["op"] == "range":
            # 以能代表该算子的端点比较
            offered_v = o["hi"] if r["op"] in ("≥", ">") else o["lo"] if r["op"] in ("≤", "<") else o["hi"]
        else:
            if o.get("value") is None:
                continue
            offered_v = convert(o["value"], o.get("unit") or r.get("unit"), r.get("unit") or o.get("unit"))
        tol = max(1e-12,1e-12*abs(rv),1e-12*abs(offered_v))
        if (r['op'] in ('≥','>') and o.get('op') in ('≤','<')) or (r['op'] in ('≤','<') and o.get('op') in ('≥','>')):
            notes.append('投标不等号方向与要求相反，不能证明同一边界')
            continue
        matched += 1
        if r["op"] in ("≥", ">"):
            # 等值只有双方都是严格同向约束时才能蕴含严格要求。
            equal = abs(offered_v-rv) <= tol
            worse = offered_v < rv-tol or (r['op']=='>' and equal and o.get('op')!='>')
            better = offered_v > rv+tol
        elif r["op"] in ("≤", "<"):
            equal = abs(offered_v-rv) <= tol
            worse = offered_v > rv+tol or (r['op']=='<' and equal and o.get('op')!='<')
            better = offered_v < rv-tol
        elif r["op"] == "value" and _labels_similar(r.get("label"), o.get("label") or r.get("label")):
            lab = (r.get("label") or "") + (o.get("label") or "")
            higher_better = any(k in lab for k in ("流量", "称量", "容积", "容量", "功率", "最大称量", "出口"))
            lower_better = any(k in lab for k in ("可读性", "感量", "线性误差", "重复性"))
            if not higher_better and not lower_better:
                # 相同则响应，不同不擅自定方向
                if abs(offered_v-rv)<=tol and o.get("op")=="value":
                    verdicts.append("响应")
                    notes.append(f"{how}: {rv}{r.get('unit')}一致")
                else:
                    matched -= 1
                continue
            if higher_better:
                worse = offered_v < rv - tol
                better = offered_v > rv + tol
            else:
                worse = offered_v > rv + tol
                better = offered_v < rv - tol
        else:
            continue
        if worse:
            verdicts.append("负偏离")
            notes.append(f"{how}: 要求{r['op']}{rv}{r.get('unit')}，投标{offered_v}")
        elif better:
            verdicts.append("正偏离")
            notes.append(f"{how}: 要求{r['op']}{rv}{r.get('unit')}，投标{offered_v}更优")
        else:
            verdicts.append("响应")
            notes.append(f"{how}: 要求{r['op']}{rv}{r.get('unit')}，投标{o.get('op')}{offered_v}满足相应边界")
    if not verdicts:
        return None, "未能对齐同单位可比数值"
    if "负偏离" in verdicts:
        return "负偏离", "；".join(notes)
    if matched < len(primary):
        return None,"；".join(notes + [f"数值约束只对齐{matched}/{len(primary)}项，其余待核验"])
    if "正偏离" in verdicts:
        return "正偏离", "；".join(notes)
    return "响应", "；".join(notes)


TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{2,}|[%％°℃]+|" + NUM)


def keywords(text: str) -> list[str]:
    stop = {"要求", "具有", "采用", "配置", "功能", "可以", "能够", "进行", "以及", "或者", "包括", "通过", "用于", "参数", "技术", "仪器"}
    toks = []
    for t in TOKEN_RE.findall(ocr_fix(text)):
        if t in stop or len(t) == 1:
            continue
        toks.append(t)
    return toks


def snippet(text: str, keys: list[str], width=90) -> str:
    ntext = ocr_fix(text)
    pos = -1
    for k in keys:
        i = ntext.find(k)
        if i >= 0:
            pos = i
            break
    if pos < 0:
        compact = re.sub(r"\s+", " ", text).strip()
        return compact[: width * 2]
    a = max(0, pos - width)
    b = min(len(text), pos + width)
    s = re.sub(r"\s+", " ", text[a:b]).strip()
    if a > 0:
        s = "…" + s
    if b < len(text):
        s = s + "…"
    return s


def find_evidences(param_text: str, pages: list[dict], topn=3) -> list[dict]:
    keys = leading_keys(param_text) + keywords(param_text)
    windows = local_windows(param_text, pages)
    pool = windows or pages
    nt_param = norm(ocr_fix(param_text))
    scored = []
    for pg in pool:
        nt = norm(ocr_fix(pg["text"]))
        if not nt:
            continue
        score = 0
        if len(nt_param) >= 8 and nt_param[:18] in nt:
            score += 10
        hit = 0
        for k in keys:
            kn = norm(k)
            if kn and kn in nt:
                hit += 1
                score += 2 if len(k) >= 3 else 1
        if hit == 0 and score == 0:
            continue
        if pg.get("kind") == "confirm":
            score += 3
        scored.append((score, hit, pg))
    scored.sort(key=lambda x: (-x[0], 0 if x[2].get("kind") == "confirm" else 1))
    evs, seen = [], set()
    for score, hit, pg in scored:
        sig = (pg["file"], pg.get("page"), pg["text"][:40])
        if sig in seen:
            continue
        seen.add(sig)
        evs.append(
            {
                "file": pg["file"],
                "page": pg["page"],
                "kind": pg["kind"],
                "source": pg["source"],
                "score": score,
                "snippet": snippet(pg["text"], keys),
            }
        )
        if len(evs) >= topn:
            break
    return evs


DEV_LABEL_RE = re.compile(r"(无偏离|正偏离|负偏离)")


def parse_explicit_deviations(pages: list[dict]) -> list[dict]:
    """按实际偏离表的一行切分招标列/投标列，不从前后行借用标签。"""
    found = []
    marker = re.compile(r"(?m)^[ \t]*★?[ \t]*(\d+(?:\.\d+)?)[ \t]*(?:[、.．](?!\d)[ \t]*)?(?=[\u4e00-\u9fffA-Za-z（(])")
    for page in pages:
        if '偏离' not in str(page.get('file') or ''):
            continue
        text = page['text']  # 列角色解析保留源字串；数值比较在后续独立规范化。
        cursor = 0
        for label in DEV_LABEL_RE.finditer(text):
            context = text[cursor:label.start()].strip();cursor = label.end()
            starts = list(marker.finditer(context))
            pair = next(((a,b) for a,b in zip(starts,starts[1:]) if a.group(1)==b.group(1)),None)
            if pair is None:
                continue
            first,second = pair
            requirement = context[first.end():second.start()].strip()
            offered = context[second.end():].strip()
            if not requirement or not offered:
                continue
            found.append({**{key:page.get(key) for key in ('file','page','source','source_sha256','source_file','source_path')},
                          'label':'无偏离' if label.group()=='无偏离' else label.group(),'raw':label.group(),
                          'context':context,'requirement_text':requirement,'offered_text':offered,'offered_column':True})
    return found


def match_explicit(param_text: str, explicit: list[dict]) -> dict | None:
    def original_key(text):
        text=unicodedata.normalize('NFKC',text or '')
        return re.sub(r'\s+','',text).rstrip(';；。.')
    exact = [row for row in explicit if original_key(param_text)==original_key(row.get('requirement_text') or '')]
    return {**exact[0],'match_score':100} if len(exact)==1 else None


def qualitative_hints(param_text: str, offered: str) -> tuple[str | None, str]:
    pt, ot = ocr_fix(param_text), ocr_fix(offered)
    if "排污阀" in pt:
        if "手动" in pt and ("全自动" in ot or "自动排污" in ot) and "手动" not in ot:
            return "待确认", "同一排污阀操作方式为自动而要求为手动，不能未经项目确认视为更优"
        if "手动" in pt and "手动" in ot:
            return "响应", "附件同样为手动排污阀"
    if "干燥机" in pt and "非耗材" in pt:
        if "变压吸附" in ot and "非耗材" not in ot:
            return "待确认", "附件未明确非耗材，缺少文字不能直接判负偏离或视为满足"
    positive_scroll=any('涡旋' in clause and '压缩机' in clause
        and not re.search(r'未(?:采用|使用|配备|配置)?|不(?:是|采用|使用|配备|配置)|非涡旋|无涡旋|可选|选配|另购|或',clause)
        for clause in re.split(r'[;；。\n]',ot))
    if "活塞压缩机" in pt and positive_scroll:
        return "负偏离", "招标为活塞压缩机，附件为涡旋式压缩机"
    # 直流电压明确不同：9 V DC vs 12V DC
    m1 = re.search(r"(\d+(?:\.\d+)?)\s*V\s*DC", pt, re.I)
    m2 = re.search(r"(\d+(?:\.\d+)?)\s*V\s*DC", ot, re.I)
    if m1 and m2:
        a, b = float(m1.group(1)), float(m2.group(1))
        if abs(a - b) > 0.05:
            return "负偏离", f"直流电压招标 {a} V DC，附件为 {b} V DC"
    return None, ""


def offered_window(param_text: str, pages: list[dict]) -> str:
    candidates = candidate_clauses(param_text,pages)
    confirmed = [candidate for candidate in candidates if candidate.get('kind')=='confirm']
    return '\n'.join(candidate['text'] for candidate in (confirmed or candidates)[:8])


def confirm_restates(param_text: str, pages: list[dict]) -> bool:
    # 只允许完整本条款复述，不接受多数关键词或整体声明。
    return any(complete_statement_in(param_text,candidate['text']) for candidate in candidate_clauses(param_text,pages))


def judge_one(param: dict, pages: list[dict], explicit: list[dict], *, peer_requirements: list[str] | None = None,
              allow_field_display: bool = True, allow_named_properties: bool = True,
              allow_response_normalization: bool = True, allow_supported_display: bool = True,
              allow_complete_bound_display: bool = True) -> dict:
    text = param['text']
    include_named=False
    if allow_named_properties:
        from named_properties import _request as named_request
        if named_request(text) is not None:
            existing=judge_one(param,pages,explicit,peer_requirements=peer_requirements,
                allow_field_display=allow_field_display,allow_named_properties=False,
                allow_response_normalization=allow_response_normalization,allow_supported_display=allow_supported_display,
                allow_complete_bound_display=allow_complete_bound_display)
            if existing['verdict'] not in ('待确认','无证据待确认') or existing.get('source_conflict'):
                return existing
            include_named=True
    ex = match_explicit(text,explicit)
    candidates = candidate_clauses(text,pages,peer_requirements=peer_requirements,include_named_properties=include_named)
    confirmed = [candidate for candidate in candidates if candidate.get('kind')=='confirm']
    candidates = confirmed or candidates
    if ex:
        candidates.insert(0,{**ex,'kind':'confirm','text':ex['offered_text'],'context_score':100,'offered_column':True})
    candidates = bind_document_scope_candidates(candidates,pages)
    candidates = [candidate for candidate in candidates if not _clause_scope_conflict(text,candidate['text'])]
    limited_contexts = [(candidate,*source_only_limitations(text,candidate)) for candidate in candidates]
    limited = [(candidate,limits) for candidate,limits,context in limited_contexts if limits]
    for candidate,limits,context in limited_contexts:
        if limits:
            candidate['text'] = context  # 待确认时也保留原始限定正文，不能仅输出被截出的正向数值。
    eligible = [candidate for candidate in candidates if not any(candidate is item for item,limits in limited)]
    fact_matches=[(candidate,proof) for candidate in eligible if (proof:=source_claim_receipt(candidate))
                  and proof.get('protocol')in {'reviewed_source_fact_match_v1','reviewed_inventory_membership_v1'}]
    def compared(candidate):
        proof=source_claim_receipt(candidate)
        if proof and proof.get('protocol')in {'reviewed_source_fact_match_v1','reviewed_inventory_membership_v1'}:
            return ('响应' if proof['comparison']['within_requested_bounds'] else '负偏离',
                    ('本地已审配置来源按完整成员/计数图比较；原值、规格及限定保留'if proof['protocol']=='reviewed_inventory_membership_v1'else '本地已审来源事实按完整范围或相同样品SD比较；实际值及独立增量/工作环境保留'))
        return compare_numeric(text,candidate['text'])
    numeric = [(candidate,*compared(candidate)) for candidate in eligible]
    qualitative = [(candidate,*qualitative_hints(text,candidate['text'])) for candidate in eligible]
    numeric_negative = [(candidate,note) for candidate,verdict,note in numeric if verdict=='负偏离']
    qualitative_negative = [(candidate,note) for candidate,verdict,note in qualitative if verdict=='负偏离']
    mass_request = parse_mass_measurement_range(text) is not None
    negated_candidates = [candidate for candidate in candidates if negated_claim_context(text,candidate['text'])
        or mass_request and any(negated_claim_context(label,candidate['text'])
                                for label in ('量程','称量范围','测量范围'))]
    from negative_object_scope import negative_object_candidates
    object_denials=negative_object_candidates(text,pages,candidates)
    negated_candidates.extend(object_denials)
    configuration_proofs = [proof for candidate in eligible if (proof:=configuration_receipt(candidate))]
    statement_proofs=[proof for candidate in eligible if (proof:=source_claim_receipt(candidate))
                      and proof.get('protocol') in {'source_statement_v1','named_source_property_v1','source_table_configuration_v1','source_native_package_property_v1','source_multi_declaration_v1','typed_sensitivity_same_load_v1','complete_statement_same_literal_scalar_v1','typed_structure_materials_AND_v1'}]
    required_quantity = quantity_item(text)
    configuration_conflict = bool(configuration_proofs and any(proof['quantity']!=required_quantity for proof in configuration_proofs))
    offered = '\n'.join(dict.fromkeys(candidate['text'] for candidate in eligible[:8]))
    combined_verdict,combined_note = compare_numeric(text,offered) if offered else (None,'无附件片段')
    # A complete mass-range request has one typed interval, not a conjunction
    # with incidental sensor mass values elsewhere on the same physical page.
    # Keep all candidates for denial/conflict checks and source evidence.
    mass_matches = ([(candidate,verdict,note) for candidate,verdict,note in numeric if verdict]
                    if mass_request else [])
    if len({candidate['text'] for candidate,verdict,note in mass_matches}) == 1:
        mass_candidate,combined_verdict,combined_note = mass_matches[0]
        offered = mass_candidate['text']
    qualitative_boundaries=(r'[;；。]|[,，]\s*(?:并且|且|并(?=具有|具备|支持|配备|拥有|含有|提供)'
                            r'|同时(?=具有|具备|支持|配备|拥有|含有|提供))')
    qualitative_parts = [part.strip() for part in re.split(qualitative_boundaries,text)
                         if part.strip() and not extract_constraints(part)]
    missing_qualitative = [part for part in qualitative_parts if not complete_statement_in(part,offered)]
    if combined_verdict and missing_qualitative and not ex:
        combined_verdict = None
        combined_note += '；另有独立非数值条件未完整取证：' + '；'.join(missing_qualitative)
    source_conflict = bool(object_denials and (configuration_proofs or statement_proofs or any(verdict in ('响应','无偏离','正偏离')for candidate,verdict,note in numeric))) or configuration_conflict or bool((numeric_negative or qualitative_negative) and any(verdict in ('响应','无偏离','正偏离') for candidate,verdict,note in numeric))
    decisive = []
    if qualitative_negative or numeric_negative:
        decisive = qualitative_negative or numeric_negative
        verdict = '负偏离'
        reason = '明确不满足优先：'+decisive[0][1]
        if source_conflict:reason += '；同设备材料另有相反声明，已保留来源冲突，须项目确认'
    elif negated_candidates:
        if object_denials:decisive=[(candidate,'已核同对象明确否定，数量缺失不构成正向事实')for candidate in object_denials]
        verdict = '无证据待确认';reason = '实际来源同字段含否定谓词，保留完整源句，不能将其截成正向承诺'
    elif configuration_conflict:
        verdict = '无证据待确认';reason = '明确配置清单存在同名不同数量或量词，保留全部源项待确认'
    elif limited and not eligible:
        verdict = '无证据待确认';reason = '来源字段含要求之外的参考、选配或适用范围限定，不能作为确定供货承诺'
    elif configuration_proofs:
        verdict = '无偏离';reason = '明确正向配置清单中闭合的名称、整数数量与量词逐项一致'
    elif fact_matches:
        verdict='无偏离';reason='本地已审来源事实与当前官方要求按类型独立比较；未替换实际值或样品条件'
        decisive=[(candidate,'完整配置成员及原始数量已核'if proof['protocol']=='reviewed_inventory_membership_v1'else'完整范围/同样品SD已核') for candidate,proof in fact_matches]
        combined_note=('完整配置成员/计数类型匹配；来源审核仅证明原事实，未预批结论'if any(p['protocol']=='reviewed_inventory_membership_v1'for c,p in fact_matches)else'范围覆盖或同样品SD上界满足；来源审核仅证明原事实，未预批结论')
    elif statement_proofs:
        verdict = '无偏离';reason = '本机已核闭合来源逐项匹配全部要求对象与属性，保留实际参数和条件；未改供货范围'
        if any(proof.get('protocol')=='source_table_configuration_v1' for proof in statement_proofs):
            combined_note='原生配置表逐行核对全部物品、规格与数量；计数无量纲，源量词为空，公开台/个仅为语法量词'
    elif combined_verdict:
        verdict = '无偏离' if combined_verdict=='响应' else combined_verdict
        reason = '同条款数值比较：'+combined_note
        if mass_matches:
            decisive = [(candidate,note) for candidate,matched_verdict,note in mass_matches]
    elif ex and ex['label'] in ('正偏离','负偏离'):
        verdict = ex['label'];reason = '厂家逐条偏离表明确标注'+ex['label']+'，投标值取该行投标列'
    elif any(verdict=='待确认' for candidate,verdict,note in qualitative):
        verdict = '无证据待确认';reason = next(note for candidate,verdict,note in qualitative if verdict=='待确认')
    elif ex and not limited and complete_statement_in(text,ex['offered_text']):
        verdict = '无偏离';reason = '厂家逐条投标列完整复述本条要求，未发现相反数值或特征'
    elif offered and complete_statement_in(text,offered):
        verdict = '无偏离';reason = '本次已核验附件完整复述本条要求，未发现同条款矛盾'
    elif candidates:
        verdict = '无证据待确认';reason = '同字段有实际投标文字，但尚未完整对齐全部约束：'+combined_note
        if limited:
            reason += '；来源另有限定，不能据其中数值自动承诺：' + '；'.join(dict.fromkeys(
                limit for candidate,limits in limited for limit in limits))
    else:
        verdict = '无证据待确认';reason = '未找到可对应本字段的已核验证据；不依据整体声明升级'
    chosen = [candidate for candidate,note in decisive] if decisive else candidates
    unique = []
    for candidate in chosen+candidates:
        signature=(candidate.get('file'),candidate.get('page'),candidate['text'])
        if not any(signature==(other.get('file'),other.get('page'),other['text']) for other in unique):unique.append(candidate)
    def projection_evidence(candidate):
        receipt = candidate.get('_verified_offered_column_receipt')
        if not isinstance(receipt,VerifiedOfferedColumnReceipt):
            return {}
        proof = receipt.metadata()
        return {'verified_offered_projection':proof,'source_bbox':proof['body_bbox'],
                'source_bbox_unit':'pt','source_bbox_basis':'verified_offered_column_body',
                'source_header_text':proof['header_text'],'source_header_bbox':proof['header_bbox']}

    evidence = [{**{key:candidate.get(key) for key in ('file','page','kind','source','source_sha256','source_file','source_path')},
                 **({'offered_column':True,'source_column':'offered'} if candidate.get('offered_column') else {}),
                 **projection_evidence(candidate),
                 **({'verified_configuration_item':configuration_receipt(candidate)} if configuration_receipt(candidate) else {}),
                 **({'verified_source_claim':source_claim_receipt(candidate),
                     'source_span':source_claim_receipt(candidate)['source_span'],
                     'source_span_basis':source_claim_receipt(candidate).get('source_span_basis','physical_source_page_text')}
                    if source_claim_receipt(candidate) and not (object_denials and verdict in ('待确认','无证据待确认')) else {}),
                 'score':candidate.get('context_score'),
                 'snippet':(source_claim_receipt(candidate)['raw_quote'] if source_claim_receipt(candidate) else candidate['text'])}
                for candidate in unique[:8]]
    expanded=[]
    for candidate,record in zip(unique[:8],evidence):
        proof=page_chain_receipt(candidate)
        if proof:
            for part in proof['parts']:
                expanded.append({**record,'page':part['page'],'snippet':part['text'],
                    'verified_page_chain':proof,'source_span':part['span'],'source_span_basis':'physical_source_page_text'})
        else:expanded.append(record)
    evidence=expanded
    main = chosen[:1] if decisive else []
    covered = set()
    required_numbers = extract_constraints(text)

    def has_display_value(candidate):
        proof=source_claim_receipt(candidate)
        if proof and proof.get('protocol') in {'source_multi_declaration_v1','typed_sensitivity_same_load_v1','complete_statement_same_literal_scalar_v1','typed_structure_materials_AND_v1','reviewed_source_fact_match_v1','reviewed_inventory_membership_v1'}:
            return True  # 仅本地opaque完整对象/载荷/原值或多声明AND图；实际值原样公开。
        if (proof and proof.get('protocol')=='named_source_property_v1'
                and proof.get('rule')=='touchscreen_size_language_color_and_input'
                and proof.get('typed_numeric_entailment',{}).get(
                    'actual_value_and_source_unit_retained_in_public_body') is True):
            return True  # 本地opaque完整五属性图已核尺寸下界；展示仍为源实际英寸值。
        if compare_nominal_capacity(text,candidate['text'])[0] is not None:
            return True  # 仅已闭合标称容积比较；保留原L/mL/m³字串。
        if compare_mass_measurement_range(text,candidate['text'])[0] is not None:
            return True  # 两端单位分别换算只用于比较，展示仍保完整原质量范围。
        if configuration_receipt(candidate):
            return True
        if candidate.get('offered_column'):
            return True
        fields = [part for part in re.split(r'[;；。]',text) if part.strip()]
        if any(complete_statement_in(part,candidate['text']) for part in fields):
            return True
        if not required_numbers:
            numbers = re.findall(NUM,text)
            return not numbers or any(re.search(r'(?<!\d)'+re.escape(number)+r'(?!\d)',candidate['text']) for number in numbers)
        values = extract_constraints(candidate['text'])
        pressure_units = {'bar','psi','mpa','kpa'}
        return any((units_compatible(r.get('unit'),o.get('unit')) or r.get('unit') and r.get('unit') == o.get('unit') or
                    r.get('unit') in pressure_units and o.get('unit') in pressure_units)
                   and not (r.get('op')=='±' and r.get('label') and not o.get('label'))
                   and (not r.get('label') or not o.get('label') or _labels_similar(r['label'],o['label']))
                   for r in required_numbers for o in values)
    if not decisive:
        for candidate in candidates[:8]:
            if not has_display_value(candidate):
                continue  # 不把屏幕像素、温度补偿标题等当成要求的测量数值。
            if any(response_norm(candidate['text']) in response_norm(item['text']) for item in main):
                continue
            hit = set(candidate.get('matched_keys') or query_keys(text))
            if not main or not hit.issubset(covered):
                main.append(candidate);covered.update(hit)
    offered_text = '\n'.join(dict.fromkeys(candidate['text'] for candidate in main)) if main else None
    offered_source_text = '\n'.join(dict.fromkeys(
        (source_claim_receipt(candidate)['raw_quote'] if source_claim_receipt(candidate) else candidate['text'])
        for candidate in main)) if main else None
    response_format = {'applied':False,'reason':'未完整取证或存在来源冲突，保留实际来源句'}
    if offered_text and evidence and verdict not in ('待确认','无证据待确认') and not source_conflict:
        offered_text,response_format = format_source_response(text,offered_text)
    claim_proofs = [proof for candidate in main if (proof := source_claim_receipt(candidate))]
    verified_source_claim = (claim_proofs[0] if len(main)==1 and len(claim_proofs)==1
                             and verdict not in ('待确认','无证据待确认') and not source_conflict else None)
    result={'id':param['id'],'device_seq':param['device_seq'],'device':param['device'],'param_n':param['param_n'],'star':param['star'],
            'req_text':text,'verdict':verdict,'reason':reason,'numeric_note':combined_note,'evidence':evidence,
            'offered_text':offered_text,'offered_components':[{**record,'text':record['snippet']} for record in evidence],
            'offered_source_text':offered_source_text,'response_format':response_format,
            **({'verified_source_claim':verified_source_claim} if verified_source_claim else {}),
            'source_conflict':source_conflict,'needs_project_confirmation':source_conflict or verdict=='无证据待确认',
            'source_limitations':[{'file':candidate.get('file'),'page':candidate.get('page'),'limitations':limits}
                                  for candidate,limits in limited],
            'judgement_basis':'本设备实际来源条款，明确矛盾优先；不读取V8答案'}
    if allow_field_display and verdict not in ('待确认','无证据待确认') and not source_conflict:
        # This adapter can shorten an already supported display only. It never
        # enters the semantic candidate/decision chain or promotes a pending row.
        from source_field_projection import field_projection_candidates
        source_identity=('file','page','source_sha256','kind','source_file','source_path')
        semantic_sources={tuple(e.get(key) for key in source_identity) for e in result['evidence']}
        projections=[candidate for page in pages for candidate in field_projection_candidates(
            text,{**page,'_source_scope_text':page.get('text') or ''})]
        projections=[candidate for candidate in projections
            if tuple(candidate.get(key) for key in source_identity) in semantic_sources
            and not source_only_limitations(text,candidate)[0]]
        if len(projections)==1:
            candidate=projections[0];proof=source_claim_receipt(candidate)
            body,metadata=format_source_response(text,candidate['text'])
            previous_body=result.get('offered_text') or ''
            record={**{key:candidate.get(key) for key in
                    ('file','page','kind','source','source_sha256','source_file','source_path')},
                'snippet':proof['raw_quote'],'verified_source_claim':proof,
                'source_span':proof['source_span'],'source_span_basis':'physical_source_page_text',
                'score':candidate.get('context_score')}
            result.update(offered_text=body,offered_source_text=proof['raw_quote'],response_format=metadata,
                verified_source_claim=proof,evidence=[record]+result['evidence'],
                offered_components=[{**record,'text':record['snippet']}]+result['offered_components'],
                display_field_projection={'protocol':'supported_source_field_display_only_v1',
                    'semantic_verdict_unchanged':verdict,'previous_body_sha256':hashlib.sha256(
                        previous_body.encode()).hexdigest()})
    if allow_response_normalization:
        from supported_normalization import normalize_supported_result
        result=normalize_supported_result(param,pages,result)
    if statement_proofs and result['verdict'] in {'无偏离','正偏离','响应'} and (
            not isinstance(result.get('offered_text'),str) or not result['offered_text'].strip()
            or not isinstance(result.get('offered_source_text'),str) or not result['offered_source_text'].strip()
            or not isinstance(result.get('verified_source_claim'),dict)):
        # A typed complete source graph cannot approve an absent public body.
        # Keep the actual evidence; never repair this by copying requirement text.
        result.update(verdict='无证据待确认',needs_project_confirmation=True,
            reason='闭合来源图尚未完整绑定实际响应正文与顶部来源凭证，保留原证据待确认')
        result.pop('verified_source_claim',None)
    if allow_supported_display:
        from bound_supported_display import apply_supported_property_display
        result=apply_supported_property_display(param,pages,result)
    if allow_complete_bound_display:
        from bound_complete_frame_display import normalize_complete_bound_result
        result=normalize_complete_bound_result(param,pages,result,peer_requirements=peer_requirements)
    return result


def response_for_segment(judgement: dict, requirement_segment: str | None = None, *,
                         positive_as_no_deviation: bool = False) -> dict:
    """给展示分段独立取值与结论，父条款结论继续单独保留。

    仅重用本条已入证据集的原始片段；不读取语料目录或参考答案。
    分段未证明时待确认，不能把另一分段的明确负偏复制过来。
    """
    from technical_response import display_offer
    whole = judgement.get('req_text') or ''
    segment = requirement_segment if requirement_segment is not None else whole
    full = requirement_segment is None or response_norm(segment) == response_norm(whole)
    if full:
        return {'source_judgement_id':judgement.get('id'),'requirement_segment':segment,
                'offered_text':display_offer(judgement),'verdict':judgement.get('verdict') or '待确认',
                'offered_source_text':judgement.get('offered_source_text',judgement.get('offered_text')),
                'response_format':copy.deepcopy(judgement.get('response_format') or {'applied':False}),
                'semantic_verdict':judgement.get('verdict') or '待确认','is_full_requirement':True,
                'reason':judgement.get('reason') or '', 'evidence':copy.deepcopy(judgement.get('evidence') or []),
                'source_conflict':bool(judgement.get('source_conflict'))}
    if not segment or segment not in whole:
        raise ValueError('展示分段必须来自当前条款完整原文')
    records = judgement.get('offered_components') or judgement.get('evidence') or []
    pages = [{**record,'text':record.get('text') or record.get('snippet') or ''} for record in records]
    param = {'id':judgement['id'],'device_seq':judgement['device_seq'],'device':judgement.get('device') or '',
             'param_n':judgement.get('param_n'), 'star':bool(judgement.get('star')), 'text':segment}
    result = judge_one(param,pages,parse_explicit_deviations(pages))
    verdict = result['verdict']
    policy_applied = positive_as_no_deviation is True and verdict == '正偏离' and not result['needs_project_confirmation']
    if policy_applied:
        verdict = '无偏离'
    return {'source_judgement_id':judgement.get('id'),'requirement_segment':segment,
            'offered_text':result.get('offered_text') or '【待确认】','verdict':verdict,
            'offered_source_text':result.get('offered_source_text'),'response_format':result['response_format'],
            'semantic_verdict':judgement.get('verdict') or '待确认','is_full_requirement':False,
            'reason':result['reason'],'evidence':result['evidence'],'source_conflict':result['source_conflict'],
            'project_expression_policy_applied':policy_applied}


# --------------- V8 match ---------------

def v8_clean_rows():
    rows = []
    for r in V8["rows"]:
        if r.get("deviation") == "合计（元）" or "合计" in (r.get("deviation_raw") or ""):
            continue
        rows.append(r)
    return rows


def assign_v8_to_params(tech_params: list[dict]):
    """把 V8 行配到本轮参数。同名多台按文本最佳匹配。"""
    by_name: dict[str, list[dict]] = defaultdict(list)
    for p in tech_params:
        by_name[re.sub(r"\s+", "", p["device"])].append(p)
    used = set()
    matches = {}  # param id -> v8 row
    unmatched_v8 = []
    for r in v8_clean_rows():
        name = re.sub(r"\s+", "", r.get("device_name") or "")
        cands = by_name.get(name) or []
        # 宽松：名称包含
        if not cands:
            for n, ps in by_name.items():
                if name and (name in n or n in name):
                    cands = ps
                    break
        if not cands:
            unmatched_v8.append(r)
            continue
        nt = norm(r.get("req_text") or "")
        best, bs = None, -1
        for p in cands:
            if p["id"] in used:
                continue
            pn = norm(p["text"])
            s = 0
            if nt and pn:
                if nt[:16] in pn or pn[:16] in nt:
                    s += 10
                # token overlap
                tk = set(keywords(r.get("req_text") or "")) & set(keywords(p["text"]))
                s += len(tk)
            if s > bs:
                bs, best = s, p
        if best and bs >= 3:
            used.add(best["id"])
            matches[best["id"]] = r
        else:
            unmatched_v8.append(r)
    return matches, unmatched_v8


def generate(work_dir: Path = WORK, comparison: Path | None = None, *, source_fact_packs=None, inventory_source_fact_packs=None) -> dict:
    global V8
    work_dir = Path(work_dir)
    req = json.loads((work_dir / "requirements.json").read_text(encoding="utf-8"))
    corpus = load_corpus(work_dir / "att_corpus",source_fact_packs=source_fact_packs,inventory_source_fact_packs=inventory_source_fact_packs)
    tech = req["tech_params"]
    peer_requirements = defaultdict(list)
    for parameter in tech:
        peer_requirements[parameter['device_seq']].append(parameter['text'])
    V8 = json.loads(Path(comparison).read_text(encoding="utf-8")) if comparison else {"rows": []}
    judgements = []
    for p in tech:
        pages = corpus.get(p["device_seq"], [])
        explicit = parse_explicit_deviations(pages)
        judgement = judge_one(p, pages, explicit,peer_requirements=peer_requirements[p['device_seq']])
        if p.get("needs_review"):
            judgement["verdict"] = "无证据待确认"
            judgement["reason"] = "招标参数原文待识别复核；" + judgement["reason"]
        for evidence in judgement["evidence"]:
            source = next((pg for pg in pages if pg["file"] == evidence["file"] and pg["page"] == evidence["page"]), None)
            if source:
                evidence["source_sha256"] = source.get("source_sha256")
                evidence["source_file"] = source.get("source_file")
                evidence["source_path"] = source.get("source_path")
        judgements.append(judgement)

    counts = Counter(j["verdict"] for j in judgements)
    v8map, unmatched_v8 = assign_v8_to_params(tech)
    agree = 0
    compared = 0
    disagreements = []
    for j in judgements:
        r = v8map.get(j["id"])
        if not r:
            j["v8_deviation"] = None
            j["v8_agree"] = None
            continue
        compared += 1
        v8v = r["deviation"]
        j["v8_deviation"] = v8v
        j["v8_raw"] = r.get("deviation_raw")
        j["v8_offered"] = r.get("offered_text")
        j["v8_agree"] = j["verdict"] == v8v
        if j["v8_agree"]:
            agree += 1
        else:
            disagreements.append(
                {
                    "id": j["id"],
                    "device": j["device"],
                    "star": j["star"],
                    "ours": j["verdict"],
                    "v8": v8v,
                    "req": j["req_text"][:120],
                    "reason": j["reason"],
                    "v8_offered": (r.get("offered_text") or "")[:120],
                }
            )

    rate = round(agree / compared, 4) if compared else None

    # 抽样：全部正/负偏离 + V8 正/负 + 部分★ + 补足 ≥30
    sample_ids = []
    def add(jid):
        if jid not in sample_ids:
            sample_ids.append(jid)

    for j in judgements:
        if j["verdict"] in {"正偏离", "负偏离"}:
            add(j["id"])
    for j in judgements:
        if j.get("v8_deviation") in {"正偏离", "负偏离"}:
            add(j["id"])
    stars = [j for j in judgements if j["star"]]
    # 全部★中的非「简单响应」+ 一部分响应
    for j in stars:
        if j["verdict"] != "响应":
            add(j["id"])
    random.Random(20261117).shuffle(stars)
    for j in stars:
        if len(sample_ids) >= 36:
            break
        add(j["id"])
    # 补无证据
    pending = [j for j in judgements if j["verdict"] == "无证据待确认"]
    random.Random(20261117).shuffle(pending)
    for j in pending:
        if len(sample_ids) >= 40:
            break
        add(j["id"])

    sample = [j for j in judgements if j["id"] in sample_ids]
    # 人工式核对在单独步骤填写 audit 字段占位
    out = {
        "n_params": len(judgements),
        "n_star": sum(1 for j in judgements if j["star"]),
        "verdict_counts": dict(counts),
        "v8_compared": compared,
        "v8_agree": agree,
        "v8_agreement_rate": rate,
        "v8_unmatched_rows": len(unmatched_v8),
        "disagreements": disagreements,
        "sample_ids": sample_ids,
        "judgements": judgements,
    }
    out["evaluation_enabled"] = comparison is not None
    out["source"] = "本机规则判定；未读取V8答案" if comparison is None else "本机规则判定；另行与显式指定阳性对照比较"
    (work_dir / "deviation_judgements.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"params={len(judgements)} verdicts={dict(counts)}")
    print(f"v8 compared={compared} agree={agree} rate={rate} unmatched_v8={len(unmatched_v8)} disagreements={len(disagreements)}")
    print(f"sample={len(sample_ids)} stars_in_sample={sum(1 for j in sample if j['star'])}")
    print("disagreements (ours vs V8):")
    for d in disagreements[:25]:
        print(f"  {d['id']} {d['device']} ours={d['ours']} v8={d['v8']} {d['req'][:60]}")
    return out


def main():
    parser = argparse.ArgumentParser(description="从识别证据生成偏离底稿；V8仅供显式评估")
    parser.add_argument("--work-dir", type=Path, default=WORK)
    parser.add_argument("--comparison", type=Path, help="可选的V8偏离行JSON，仅作生成后的评估")
    args = parser.parse_args()
    generate(args.work_dir, args.comparison)


if __name__ == "__main__":
    main()

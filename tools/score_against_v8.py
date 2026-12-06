#!/usr/bin/env python3
"""Evaluation-only, reference-denominated reproduction score; never generation input.

An exact accepted positive control is 100. Other documents earn points only for
located matches or explicit, hash-bound human reviews with local evidence.
This is NOT the procurer's official tender score.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import io
import json
from pathlib import Path
import re
import unicodedata

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from PIL import Image

from v8_benchmark import _heading_level, LABEL_RX, normalize_field_value

VERSION = "1.0"
CATEGORIES = {"requirements": ("原文、数字单位及★保真", 20),
              "technical": ("投标参数、偏离及品牌型号", 35),
              "business": ("主体、商务及方案", 15),
              "evidence": ("附件证据与溯源", 20),
              "layout": ("结构版式", 10)}
PENDING = re.compile(r"待确认|待识别|待复核|待填写|未识别|pending", re.I)
ORDINAL = re.compile(r"^\s*(\d+(?:\.\d+)*)(?:[、.:]\s*|\s+)")
NUMBER_UNIT = re.compile(r"[<>≤≥±]?\s*[+-]?\d+(?:\.\d+)?(?:\s*[A-Za-zμµ°℃%³²]+(?:/[A-Za-zμµ°℃%³²]+)*)?")
LAYOUT_REQUIRED = ("Q-IMG-003", "Q-IMG-005", "Q-PGN-003", "Q-SKW-001")
REVIEWABLE = {"response", "business", "image", "proof", "trace"}


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _norm(text):
    # Spaces and Unicode compatibility typography only. No case folding,
    # numerical substitutions, inequalities, units, or body digits discarded.
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def _plain(text):
    return re.sub(r"^\s*[★☆]\s*", "", unicodedata.normalize("NFKC", text or ""))


def _canonical_pair(expected, actual):
    """Remove a reference's identified ordinal, never an arbitrary actual number.

    If the candidate omits an ordinal, its first real value stays intact. In
    particular ``★1 7 英寸`` cannot match ``英寸`` or ``6 英寸``.
    Group captions and subheadings remain part of the required wording.
    """
    left, right = _plain(expected), _plain(actual)
    lm = ORDINAL.match(left)
    if lm:
        rm = ORDINAL.match(right)
        left = left[lm.end():]
        if rm and rm.group(1) == lm.group(1):
            right = right[rm.end():]
    return _norm(left), _norm(right)


def _text(tc):
    return "\n".join(
        "".join(t.text or "" for t in p.iter(qn("w:t"))) for p in tc.findall(qn("w:p")))


def _read(path):
    path = Path(path).resolve()
    doc = Document(path)
    paragraphs, headings, tables, images, fields = [], [], [], [], defaultdict(list)
    section, pi, ti = "front", 0, 0
    heading_path=[]
    heading_occurrences=Counter()
    for element in doc.element.body:
        if element.tag == qn("w:p"):
            p = Paragraph(element, doc)
            text = p.text.strip()
            level = _heading_level(p)
            if level is not None and text:
                section = _norm(text)
                while heading_path and heading_path[-1]['level']>=level:
                    heading_path.pop()
                parent=tuple((h['level'],h['text'],h['occurrence']) for h in heading_path)
                occurrence_key=(parent,level,section)
                heading_occurrences[occurrence_key]+=1
                heading_path.append({'level':level,'text':section,
                    'occurrence':heading_occurrences[occurrence_key],'location':f'paragraph[{pi}]'})
                headings.append({"text": _norm(text), "level": level, "location": f"paragraph[{pi}]"})
            style = p.style.name if p.style else ""
            if text and level is None and not re.search(r"TOC|目录|caption|题注", style, re.I) and not re.match(r"^[图表]\s*\d+", text):
                paragraphs.append({"text": text, "section": section, "location": f"paragraph[{pi}]",
                    "heading_path":[dict(h) for h in heading_path]})
            label = LABEL_RX.match(_norm(text))
            if label:
                from v8_benchmark import LABELS
                fields[LABELS[label.group(1)]].append(normalize_field_value(label.group(2)))
            pi += 1
        elif element.tag == qn("w:tbl"):
            grid = element.find(qn("w:tblGrid"))
            rows, prior = [], {}
            for ri, tr in enumerate(element.findall(qn("w:tr"))):
                row, col = [], 0
                for ci, tc in enumerate(tr.findall(qn("w:tc"))):
                    text = _text(tc)
                    props = tc.find(qn("w:tcPr"))
                    span = props.find(qn("w:gridSpan")) if props is not None else None
                    vm = props.find(qn("w:vMerge")) if props is not None else None
                    n = int(span.get(qn("w:val"))) if span is not None else 1
                    if vm is not None and vm.get(qn("w:val"), "continue") == "continue":
                        if col not in prior:
                            raise ValueError(f"孤立的纵向合并：table[{ti}].row[{ri}].column[{col}]")
                        text = prior[col]
                    for j in range(n):
                        row.append({"text": text, "location": f"table[{ti}].row[{ri}].column[{col+j}]", "physical_col": ci})
                        prior[col+j] = text
                    col += n
                rows.append(row)
            tables.append({"rows": rows, "columns": len(grid) if grid is not None else 0, "location": f"table[{ti}]"})
            ti += 1
    for node in doc.element.body.iter():
        rid = node.get(qn("r:embed")) or node.get(qn("r:link")) if node.tag == qn("a:blip") else node.get(qn("r:id")) if node.tag.endswith("}imagedata") else None
        if not rid:
            continue
        rel = doc.part.rels.get(rid)
        rec = {"location": f"image[{len(images)}]", "pixel_sha256": None, "asset_sha256": None}
        if rel is not None and not rel.is_external:
            blob = rel.target_part.blob
            rec["asset_sha256"] = hashlib.sha256(blob).hexdigest()
            try:
                with Image.open(io.BytesIO(blob)) as im:
                    im.load()
                    rgb = im.convert("RGBA")
                    rec["pixel_sha256"] = hashlib.sha256(str(rgb.size).encode()+rgb.tobytes()).hexdigest()
            except Exception as exc:
                rec["decode_error"] = type(exc).__name__
        images.append(rec)
    sections = []
    for s in doc.sections:
        val = {n: round(getattr(s, n).pt, 3) if getattr(s, n) is not None else None for n in
               ("page_width", "page_height", "top_margin", "bottom_margin", "left_margin", "right_margin", "header_distance", "footer_distance")}
        val["start_type"] = int(s.start_type)
        pg = s._sectPr.find(qn("w:pgNumType"))
        val["pagination"] = dict(pg.attrib) if pg is not None else {}
        val["different_first_page"] = s.different_first_page_header_footer
        sections.append(val)
    quote = [i for i, t in enumerate(tables) if t["rows"] and len(t["rows"][0]) >= 12 and
             "招标" in t["rows"][0][4]["text"] and "投标" in t["rows"][0][5]["text"] and "偏离" in t["rows"][0][6]["text"]]
    if len(quote) != 1:
        raise ValueError("需要唯一、可识别的12列技术参数/报价表")
    qt, clauses, order, devices = tables[quote[0]], [], Counter(), {}
    for row in qt["rows"][1:]:
        if not row or not re.fullmatch(r"\d+", _norm(row[0]["text"])):
            if row and "合计" in row[0]["text"]:
                continue
            raise ValueError(f"无法定位设备条款：{row[0]['location'] if row else qt['location']}")
        if len(row) != 12 or not row[4]["text"].strip():
            raise ValueError(f"不完整的技术条款：{row[0]['location']}")
        device = int(_norm(row[0]["text"]));order[device] += 1
        rec = {"device": device, "ordinal": order[device], "name": row[1]["text"],
               "requirement": row[4]["text"], "response": row[5]["text"], "verdict": row[6]["text"],
               "location": row[4]["location"], "response_location": row[5]["location"], "verdict_location": row[6]["location"]}
        clauses.append(rec)
        devices.setdefault(device, {"name": row[1]["text"], "model": row[2], "brand": row[3],
                                   "unit": row[7], "quantity": row[8], "unit_price": row[9], "subtotal": row[10], "proof": row[11]})
    if not clauses:
        raise ValueError("参考/候选技术表没有可定位条款")
    return dict(path=path, sha256=_sha(path), paragraphs=paragraphs, headings=headings, tables=tables,
                quote=quote[0], clauses=clauses, devices=devices, images=images, sections=sections, fields=dict(fields))


def _paragraph_scope(paragraph):
    return tuple((h['level'],h['text'],h['occurrence']) for h in paragraph['heading_path'])


def _normalization_spans(text):
    """Map normalized characters to their contributing raw codepoint covers.

    Re-normalizing prefixes handles composed characters and compatibility
    expansions. Raw covers may overlap for a single expanding character;
    normalized spans, which never overlap/reuse, are authoritative.
    """
    value='';covers=[]
    for i in range(len(text)):
        updated=_norm(text[:i+1]);shared=0
        while shared<min(len(value),len(updated)) and value[shared]==updated[shared]:shared+=1
        start=min([i]+[span[0] for span in covers[shared:]])
        covers=covers[:shared]+[(start,i+1)]*(len(updated)-shared)
        value=updated
    return value,covers


def _monotonic_paragraph_groups(expected,actual):
    """Maximum exact 1:N/N:1 matches in order, without skipped group content."""
    left=[_norm(p['text']) for p in expected];right=[_norm(p['text']) for p in actual]
    n,m=len(left),len(right)
    zero=(0,0,0)
    scores=[[zero]*(m+1) for _ in range(n+1)]
    moves={}
    for i in range(n-1,-1,-1):
        for j in range(m-1,-1,-1):
            # Prefer preserving an earlier reference unit on equal coverage.
            best=scores[i][j+1];move=('actual',i,j+1)
            if scores[i+1][j]>best:best=scores[i+1][j];move=('reference',i+1,j)
            options=[]
            joined=''
            for end in range(j,m):
                joined+=right[end]
                if joined==left[i]:options.append((i+1,end+1));break
                if not left[i].startswith(joined):break
            joined=''
            for end in range(i,n):
                joined+=left[end]
                if joined==right[j]:
                    if (end+1,j+1) not in options:options.append((end+1,j+1))
                    break
                if not right[j].startswith(joined):break
            for ri,aj in options:
                tail=scores[ri][aj]
                trial=(tail[0]+ri-i,tail[1]+int(ri-i==aj-j==1),tail[2]-(aj-j))
                if trial>=best:best=trial;move=('match',ri,aj)
            scores[i][j]=best;moves[(i,j)]=move
    groups=[];i=j=0
    while i<n and j<m:
        kind,ri,aj=moves[(i,j)]
        if kind=='match':groups.append((i,ri,j,aj))
        i,j=ri,aj
    return groups


def _business_paragraph_alignment(expected,actual):
    reference_scopes=defaultdict(list);actual_scopes=defaultdict(list)
    for p in expected:reference_scopes[_paragraph_scope(p)].append(p)
    for p in actual:actual_scopes[_paragraph_scope(p)].append(p)
    aligned={};diagnostics=[]
    for scope,reference_rows in reference_scopes.items():
        candidate_rows=actual_scopes.get(scope,[])
        groups=_monotonic_paragraph_groups(reference_rows,candidate_rows)
        matched_indices={}
        for ri,rj,ai,aj in groups:
            actual_group=candidate_rows[ai:aj]
            normalized=[_normalization_spans(p['text']) for p in actual_group]
            cursor=0
            for index in range(ri,rj):
                p=reference_rows[index];length=len(_norm(p['text']))
                start,stop=(cursor,cursor+length) if rj-ri>1 else (0,sum(len(v[0]) for v in normalized))
                spans=[];offset=0
                for candidate,(normalized_text,covers) in zip(actual_group,normalized):
                    first=max(start-offset,0);last=min(stop-offset,len(normalized_text))
                    if first<last:
                        contributors=covers[first:last];raw_start=min(s[0] for s in contributors);raw_stop=max(s[1] for s in contributors)
                        spans.append({'location':candidate['location'],'normalized_span':[first,last],
                            'raw_cover_span':[raw_start,raw_stop],'raw_cover_text':candidate['text'][raw_start:raw_stop],
                            'normalized_text':normalized_text[first:last]})
                    offset+=len(normalized_text)
                assert ''.join(s['normalized_text'] for s in spans)==_norm(p['text'])
                aligned[p['location']]={'status':'match','actual':'\n'.join(s['raw_cover_text'] for s in spans),
                    'actual_locations':[s['location'] for s in spans],'actual_spans':spans,
                    'reference_heading_path':p['heading_path'],'actual_heading_path':actual_group[0]['heading_path'],
                    'alignment_kind':f'{rj-ri}:{aj-ai}','candidate_locations':[]}
                matched_indices[index]=(ai,aj);cursor+=length
        for index,p in enumerate(reference_rows):
            if p['location'] in aligned:continue
            previous=[(ri,bounds) for ri,bounds in matched_indices.items() if ri<index]
            following=[(ri,bounds) for ri,bounds in matched_indices.items() if ri>index]
            lo=max(previous,key=lambda row:row[0])[1][1] if previous else 0
            hi=min(following,key=lambda row:row[0])[1][0] if following else len(candidate_rows)
            candidates=candidate_rows[lo:hi]
            aligned[p['location']]={'status':'pending','actual':'\n'.join(row['text'] for row in candidates),
                'actual_locations':[],'actual_spans':[],'reference_heading_path':p['heading_path'],
                'actual_heading_path':candidates[0]['heading_path'] if candidates else [],
                'alignment_kind':None,'candidate_locations':[row['location'] for row in candidates],
                'candidate_scope_only':True}
        diagnostics.append({'heading_path':[{'level':level,'text':name,'occurrence':occurrence} for level,name,occurrence in scope],
            'reference_locations':[p['location'] for p in reference_rows],
            'candidate_paragraphs':candidate_rows,
            'exact_groups':[{'reference_locations':[p['location'] for p in reference_rows[ri:rj]],
                             'actual_locations':[p['location'] for p in candidate_rows[ai:aj]]}
                            for ri,rj,ai,aj in groups]})
    return aligned,{'strategy':'full_heading_path_occurrence_monotonic_exact_1_to_n_or_n_to_1',
        'normalization':'NFKC and whitespace only; no wording/digit/unit/star removal',
        'span_basis':'normalized_span uses NFKC-without-whitespace codepoints; raw_cover_span uses exposed paragraph text codepoints',
        'pending_diagnostic':'candidate_locations/actual for pending are only unmatched chapter gaps between exact anchors, not confirmed equivalents',
        'reference_paragraphs':len(expected),'matched_paragraphs':sum(v['status']=='match' for v in aligned.values()),'scopes':diagnostics}


def _image_matches(reference,actual,*,work_dir,self_control):
    """Allocate occurrences once; only exact pixels or fresh dual replay edges."""
    from reference_image_equivalence import inspect_docx_images,verify_equivalences
    left,right=reference['images'],actual['images']
    edges=defaultdict(dict)
    direct_pairs=[(i,j) for i,a in enumerate(left) for j,b in enumerate(right)
        if (a['pixel_sha256'] or a['asset_sha256']) and
        (a['pixel_sha256'] or a['asset_sha256'])==(b['pixel_sha256'] or b['asset_sha256'])]
    evaluation={'method':'exact_pixels_or_verified_common_source_dual_replay','proof_path':None,
        'proof_file_sha256':None,'evaluated':False,'report':None,'errors':[]}
    if direct_pairs:
        try:
            # A positive-control identity remains explicitly accepted. Other
            # same-asset images must not bypass visible crop/hidden boundaries.
            if self_control:
                visible_left=[True]*len(left);visible_right=[True]*len(right)
            else:
                lmeta=inspect_docx_images(reference['path']);rmeta=inspect_docx_images(actual['path'])
                if len(lmeta)!=len(left) or len(rmeta)!=len(right) or any(a['asset_sha256']!=b['asset_sha256'] for a,b in zip(lmeta,left)) or any(a['asset_sha256']!=b['asset_sha256'] for a,b in zip(rmeta,right)):
                    raise ValueError('实际DOCX图像目录或SHA在核验时不一致')
                visible_left=[not row['display_pending_reason'] for row in lmeta]
                visible_right=[not row['display_pending_reason'] for row in rmeta]
            for i,j in direct_pairs:
                if visible_left[i] and visible_right[j]:
                    edges[i][j]={'basis':'accepted_reference_identity' if self_control else 'exact_decoded_pixels','proof':None}
        except Exception as exc:evaluation['errors'].append(f'direct_display_check: {type(exc).__name__}: {exc}')
    artifact=actual['path'].parent
    candidates=[artifact/'reference_image_equivalence.proofs.json']
    if work_dir is not None:candidates.append(Path(work_dir)/'reference_image_equivalence.proofs.json')
    proof_path=next((p for p in candidates if p.is_file()),None)
    if proof_path is not None and not self_control:
        evaluation.update(proof_path=str(proof_path.resolve()),proof_file_sha256=_sha(proof_path))
        try:
            data=json.loads(proof_path.read_text())
            package=None
            if work_dir is not None:
                from repo_paths import load_paths
                package=load_paths(Path(work_dir).resolve().parent).get('package_root')
            # An empty stale manifest proposes no equivalence. Re-evaluate the
            # real images with no claims, never refresh a nonempty stale proof.
            expected_keys={'schema_version','reference_docx_sha256','candidate_docx_sha256','proofs'}
            empty_manifest=isinstance(data,dict) and set(data)==expected_keys and data.get('schema_version')=='1.0.0' and data.get('proofs')==[]
            if empty_manifest and (data['reference_docx_sha256']!=reference['sha256'] or data['candidate_docx_sha256']!=actual['sha256']):
                data=[];evaluation['binding_handling']='stale_empty_manifest_has_no_claims'
            if not package and data not in ([],None) and not empty_manifest:
                raise ValueError('非空图像等价证明缺少显式资料包根目录')
            report=verify_equivalences(reference['path'],actual['path'],data,
                package_root=Path(package) if package else Path(work_dir or artifact))
            if (report['reference_docx_sha256']!=reference['sha256'] or report['candidate_docx_sha256']!=actual['sha256']
                    or report['reference_image_count']!=len(left) or report['candidate_image_count']!=len(right)):
                raise ValueError('图像证明报告未绑定当前完整DOCX图像目录')
            evaluation.update(evaluated=True,report=report)
            if report.get('invalid_proofs'):
                evaluation['errors'].append('dual_replay: 存在未对应当前参考occurrence的无效证明')
            for row in report['images']:
                if row.get('status')!='match':continue
                proof=row.get('proof') or {};replay=proof.get('replay') or {}
                i=row['reference_index'];j=proof.get('candidate_index')
                if (not isinstance(i,int) or isinstance(i,bool) or not 0<=i<len(left)
                        or not isinstance(j,int) or isinstance(j,bool) or not 0<=j<len(right)):
                    raise ValueError('图像证明返回非法occurrence')
                for side,image in (('reference',left[i]),('candidate',right[j])):
                    record=replay.get(side) or {}
                    if record.get('asset_sha256')!=image['asset_sha256'] or record.get('pixel_sha256')!=image['pixel_sha256'] or record.get('replayed_pixel_sha256')!=image['pixel_sha256'] or not record.get('transform'):
                        raise ValueError('图像等价缺少完整双侧实际/重放像素证明')
                if j not in edges[i]:edges[i][j]={'basis':'exact_common_source_dual_replay','proof':proof}
        except Exception as exc:evaluation['errors'].append(f'dual_replay: {type(exc).__name__}: {exc}')
    # Exact evidence edges form a bipartite occurrence graph. Maximal matching
    # prevents direct matches and replay proofs from consuming one image twice.
    owners={}
    def place(index,seen):
        for candidate in sorted(edges[index]):
            if candidate in seen:continue
            seen.add(candidate)
            if candidate not in owners or place(owners[candidate],seen):
                owners[candidate]=index;return True
        return False
    for index in range(len(left)):place(index,set())
    allocation={index:{'candidate_index':candidate,**edges[index][candidate]} for candidate,index in owners.items()}
    evaluation['allocations']=[{'reference_index':i,'candidate_index':row['candidate_index'],'verification_basis':row['basis']} for i,row in sorted(allocation.items())]
    evaluation['matched_reference_occurrences']=len(allocation)
    evaluation['pending_reference_occurrences']=len(left)-len(allocation)
    return allocation,evaluation


def _reviews(work_dir, actual, reference):
    if work_dir is None or not (Path(work_dir)/"score_reviews.json").exists():
        return {}
    data = json.loads((Path(work_dir)/"score_reviews.json").read_text())
    if data.get("schema_version") != VERSION or data.get("candidate_sha256") != actual["sha256"] or data.get("reference_sha256") != reference["sha256"]:
        raise ValueError("人工评分复核文件版本或DOCX SHA不匹配")
    out = {}
    for r in data.get("reviews", []):
        key = r.get("item_id")
        if not key or key in out or r.get("status") != "human_verified" or r.get("decision") not in ("equivalent", "not_equivalent") or not all(str(r.get(k, "")).strip() for k in ("reviewer", "reviewed_at", "rationale")):
            raise ValueError("人工评分复核字段缺失、重复或状态不合法")
        if not r.get("evidence"):
            raise ValueError("人工评分复核必须提供真实本地证据")
        for ev in r["evidence"]:
            p = Path(ev.get("path", ""))
            if not p.is_absolute():
                p = Path(work_dir)/p
            if not p.is_file() or not re.fullmatch(r"[0-9a-f]{64}", str(ev.get("sha256", ""))) or _sha(p) != ev["sha256"] or ("page" in ev and (not isinstance(ev["page"], int) or isinstance(ev["page"], bool) or ev["page"] < 1)):
                raise ValueError("人工评分证据缺失、SHA不符或页码非法")
            if "page" in ev:
                if p.read_bytes()[:5] == b"%PDF-":
                    from pdf_safe import open_pdf
                    document = open_pdf(p)
                    try:count = len(document)
                    finally:document.close()
                else:
                    try:
                        with Image.open(p) as im:count = im.n_frames
                    except Exception as exc:
                        raise ValueError("该证据格式不能验证物理页码；请提供可核验页面资产") from exc
                if ev["page"] > count:
                    raise ValueError("人工评分证据页码超出真实物理页数")
        out[key] = r
    return out


def _mapping(work_dir, actual, reference):
    """Optional reversible split/join mapping; never accepts omitted content."""
    if work_dir is None or not (Path(work_dir)/"score_alignment.json").exists():
        return []
    data = json.loads((Path(work_dir)/"score_alignment.json").read_text())
    if data.get("candidate_sha256") != actual["sha256"] or data.get("reference_sha256") != reference["sha256"] or data.get("schema_version") != VERSION:
        raise ValueError("结构分行映射版本或DOCX SHA不匹配")
    return data.get("groups", [])


def _align(actual, reference, groups):
    a = {(r["device"], r["ordinal"]): r for r in actual["clauses"]}
    b = {(r["device"], r["ordinal"]): r for r in reference["clauses"]}
    result, used_a, used_b = {}, set(), set()
    for group in groups:
        device = group.get("device")
        if not isinstance(device,int) or isinstance(device,bool) or device<1 or any(not isinstance(n,int) or isinstance(n,bool) or n<1 for n in group.get("candidate_ordinals",[])+group.get("reference_ordinals",[])):
            raise ValueError("结构分行映射设备号及行序须为正整数")
        aa = [(device, n) for n in group.get("candidate_ordinals", [])]
        bb = [(device, n) for n in group.get("reference_ordinals", [])]
        if not aa or not bb or any(k not in a or k in used_a for k in aa) or any(k not in b or k in used_b for k in bb) or len(set(aa)) != len(aa) or len(set(bb)) != len(bb) or aa != sorted(aa) or bb != sorted(bb):
            raise ValueError("结构分行映射重复、跨设备、乱序或不存在")
        # No fuzzy comparison, removal of headings, stars, numbers or units.
        if _norm("".join(a[k]["requirement"] for k in aa)) != _norm("".join(b[k]["requirement"] for k in bb)):
            raise ValueError("结构分行不可逆：完整要求文本不能无损复原")
        candidate = {"requirement": "".join(a[k]["requirement"] for k in aa),
                     "response": "".join(a[k]["response"] for k in aa),
                     "verdict": a[aa[0]]["verdict"] if len({_norm(a[k]["verdict"]) for k in aa}) == 1 else "【待确认：分行结论不一致】",
                     "location": ",".join(a[k]["location"] for k in aa), "grouped": True}
        # Group points belong to all original reference rows, not new rows.
        for k in bb:
            result[k] = (candidate, {"requirement": "".join(b[j]["requirement"] for j in bb), "response": "".join(b[j]["response"] for j in bb), "verdict": b[k]["verdict"]})
        used_a.update(aa);used_b.update(bb)
    counts_a = Counter(r["device"] for r in actual["clauses"])
    counts_b = Counter(r["device"] for r in reference["clauses"])
    remaining_a = counts_a - Counter(k[0] for k in used_a)
    remaining_b = counts_b - Counter(k[0] for k in used_b)
    for key, expected in b.items():
        if key in used_b:
            continue
        observed = a.get(key)
        # An omitted row must not silently shift subsequent response identities.
        if observed and key not in used_a and remaining_a[key[0]] == remaining_b[key[0]] and _norm(expected["name"]) == _norm(observed["name"]) and _canonical_pair(expected["requirement"], observed["requirement"])[0] == _canonical_pair(expected["requirement"], observed["requirement"])[1]:
            result[key] = (observed, expected);used_a.add(key)
    return result, [a[k] for k in a if k not in used_a]


def score(candidate_docx, reference_docx, *, work_dir=None, layout_report=None):
    """Return a fixed 100-point reproduction score, coverage and 99-point gates.

    ``work_dir`` may contain only evaluation-side score_reviews.json and
    score_alignment.json; those hash-bound files are never generation inputs.
    ``layout_report`` is a calibrated checker report dict or JSON path.
    """
    actual, reference = _read(candidate_docx), _read(reference_docx)
    self_control = actual["sha256"] == reference["sha256"]
    reviews = _reviews(work_dir, actual, reference)
    aligned, extra_clauses = _align(actual, reference, _mapping(work_dir, actual, reference))
    units, blockers, exclusions = [], [], []

    def add(group, category, location, status, reason, *, expected=None, observed=None, mandatory=True, critical=None, basis=None):
        key = f"{group}:{location}"
        review = reviews.get(key)
        if review and group not in REVIEWABLE:
            raise ValueError(f"该评分组不允许人工覆盖保真要求：{key}")
        if review and group in REVIEWABLE and status != "match":
            if review["decision"] == "equivalent":
                status, basis, reason = "reviewed_match", "human_verified", review["rationale"]
            else:
                status, reason = "mismatch", review["rationale"]
        unit = dict(id=key, group=group, category=category, reference_location=location,
                    status=status, mandatory=mandatory, reason=reason, verification_basis=basis or "located_docx_comparison")
        if expected is not None: unit["expected"] = expected
        if observed is not None: unit["actual"] = observed
        units.append(unit)
        if critical and status not in ("match", "reviewed_match"):
            blockers.append({"code":critical,"item_id":key,"message":reason})
        return unit

    for e in reference["clauses"]:
        key = (e["device"],e["ordinal"]);pair=aligned.get(key)
        a, exp = pair if pair else (None, e)
        loc=e["location"];star="★" in e["requirement"] or "☆" in e["requirement"]
        actual_star=bool(a) and ("★" in a["requirement"] or "☆" in a["requirement"])
        if a and a.get("grouped"):
            # Complete grouped requirement text was already proven reversible.
            # Do not assign another constituent row's star to this row.
            actual_star=star
        if a:
            left,right=_canonical_pair(exp["requirement"],a["requirement"])
        else:
            left,right=_canonical_pair(e["requirement"],"")
        for group, same in (("requirement",left==right), ("numeric_units",NUMBER_UNIT.findall(left)==NUMBER_UNIT.findall(right)), ("star",star == actual_star)):
            add(group,"requirements",loc,"match" if a and same else "unmatched" if a is None else "mismatch", "要求正文/数值单位/★必须保真；额外★作为复现差异单列，不自动指控原有★条款丢失" if a else "条款未严格对齐，未推定其响应正确",expected=e["requirement"],observed=a["requirement"] if a else None,critical="star_substantive_issue" if star else None)
        for group,field in (("response","response"),("verdict","verdict")):
            observed=a[field] if a else ""
            if not a:status="unmatched"
            elif not observed.strip():status="missing"
            elif PENDING.search(observed):status="pending"
            elif group=="response":status="match" if _canonical_pair(exp[field],observed)[0]==_canonical_pair(exp[field],observed)[1] else "pending"
            else:status="match" if _norm(exp[field])==_norm(observed) else "mismatch"
            add(group,"technical",e[f"{field}_location"] if field+"_location" in e else loc,status,"投标参数正文须等值复现；标签一致不能代替参数正文核对" if group=="response" else "偏离结论逐条比较",expected=exp[field],observed=observed,critical="star_substantive_issue" if star else None)
    for device,e in reference["devices"].items():
        a=actual["devices"].get(device)
        for field in ("model","brand","unit","quantity","unit_price","subtotal"):
            observed=a[field]["text"] if a else "";expected=e[field]["text"]
            status="missing" if not observed else "pending" if PENDING.search(observed) else "match" if _norm(expected)==_norm(observed) else "mismatch"
            add("brand_model","technical",e[field]["location"],status,"品牌型号、计量单位、数量和报价展示须与标准答案核对；V8空报价不是待确认",expected=expected,observed=observed,critical="key_identity_missing" if field in ("model","brand") and status in ("pending","missing") else "key_device_identity_mismatch" if field in ("model","brand") and status=="mismatch" else None)

    business_matches,business_alignment=_business_paragraph_alignment(reference['paragraphs'],actual['paragraphs'])
    for p in reference["paragraphs"]:
        match=business_matches[p['location']]
        item=add("business","business",p["location"],match['status'],
            "完整标题路径/出现序号限定章节，按单调顺序仅允许完整字符严格等值的1:N/N:1分段；待判actual仅是章内候选诊断",
            expected=p['text'],observed=match['actual'])
        item.update({k:v for k,v in match.items() if k not in ('status','actual')})
    # The last four-column table is the technical proof index; score that under
    # evidence, not twice as business content. The quote table is also separate.
    proof_tables={i for i,t in enumerate(reference["tables"]) if t["columns"]==4 and t["rows"] and "证明材料" in "".join(c["text"] for c in t["rows"][0])}
    for ti,t in enumerate(reference["tables"]):
        if ti==reference["quote"] or ti in proof_tables:continue
        at=actual["tables"][ti] if ti<len(actual["tables"]) else None
        for ri,row in enumerate(t["rows"]):
            seen=set()
            for ci,cell in enumerate(row):
                if not cell["text"].strip() or cell["physical_col"] in seen:continue
                seen.add(cell["physical_col"])
                observed=at["rows"][ri][ci]["text"] if at and ri<len(at["rows"]) and ci<len(at["rows"][ri]) else ""
                status="missing" if not observed else "pending" if PENDING.search(observed) else "match" if _norm(cell["text"])==_norm(observed) else "pending"
                add("business","business",cell["location"],status,"主体、业绩及商务表格非空单元格逐项核对",expected=cell["text"],observed=observed,critical="key_identity_missing" if ti in (1,2,3) and status in ("pending","missing") else None)

    evidence_chain=None
    chain_error=None
    artifact=Path(candidate_docx).resolve().parent
    if not self_control and work_dir is not None and all((artifact/name).is_file() for name in ('build_meta.json','caption_audit.json','picture_fit.json')) and Path(candidate_docx).with_suffix('.pdf').is_file():
        try:
            from evidence_chain import validate_evidence_chain
            evidence_chain=validate_evidence_chain(candidate_docx,work_dir=work_dir)
        except Exception as exc:
            chain_error=f'{type(exc).__name__}: {exc}'
            blockers.append(dict(code='evidence_chain_unverified',item_id='evidence',message=chain_error))
    trace_verified=bool(evidence_chain and evidence_chain.get('trace_complete') and evidence_chain.get('image_count',0)>=len(reference['images']))
    proof_by_device={r['device']:r for r in (evidence_chain or {}).get('devices',[])}
    image_allocations,image_equivalence=_image_matches(reference,actual,work_dir=work_dir,self_control=self_control)
    for error in image_equivalence['errors']:
        blockers.append(dict(code='image_equivalence_check_error',item_id='image',message=error))
    for image_index,image in enumerate(reference["images"]):
        h=image["pixel_sha256"] or image["asset_sha256"]
        allocation=image_allocations.get(image_index)
        matched=actual['images'][allocation['candidate_index']] if allocation else None
        item=add("image","evidence",image["location"],"match" if matched else "pending",
            "实际完整像素相同，或同一源区域双侧确定变换现场重放；相同尺寸/来源/旧报告不构成证明",
            expected=h,observed=(matched['pixel_sha256'] or matched['asset_sha256']) if matched else None,
            critical="core_evidence_unverified",basis=allocation['basis'] if allocation else None)
        item.update(reference_image_index=image_index,actual_image_index=allocation['candidate_index'] if allocation else None,
            reference_asset_sha256=image['asset_sha256'],actual_asset_sha256=matched['asset_sha256'] if matched else None)
        if allocation and allocation.get('proof'):item['common_source_dual_replay_proof']=allocation['proof']
        add("trace","evidence",image["location"],"match" if self_control or trace_verified else "pending","阳性对照本身的已接受来源" if self_control else "独立原件→缓存→实际DOCX→唯一PDF图题页机器链全部闭合；仅证明来源，不代替V8图像等价" if trace_verified else "来源机器链未完全闭合，保留待核验；可提供有证据的独立复核",critical="core_evidence_unverified",basis="accepted_reference_identity" if self_control else "independent_all_candidate_source_chains" if trace_verified else None)
    for device,e in reference["devices"].items():
        a=actual["devices"].get(device);observed=a["proof"]["text"] if a else ""
        verified=proof_by_device.get(device,{}).get('status')=='verified'
        status="match" if self_control or verified else "pending" if observed.strip() else "missing"
        add("proof","evidence",e["proof"]["location"],status,"实际报价/索引范围已与该设备全部唯一图题图片页及构建SHA闭合" if verified else "证明页码须指向该设备的实际证据；页码非空或范围合法不能证明内容正确",expected=e["proof"]["text"],observed=observed,critical="core_evidence_unverified",basis="accepted_reference_identity" if self_control else "independent_device_page_chain" if verified else None)

    def structure_item(name,expected,observed):
        add("structure","layout",name,"match" if expected==observed else "mismatch","DOCX结构按固定V8标准核对",expected=expected,observed=observed)
    structure_item("heading_sequence",[(h["level"],h["text"]) for h in reference["headings"]],[(h["level"],h["text"]) for h in actual["headings"]])
    structure_item("table_shapes",[(len(t["rows"]),t["columns"]) for t in reference["tables"]],[(len(t["rows"]),t["columns"]) for t in actual["tables"]])
    structure_item("section_geometry_and_pagination",reference["sections"],actual["sections"])
    structure_item("field_values_and_counts",{k:sorted(v) for k,v in reference["fields"].items()},{k:sorted(v) for k,v in actual["fields"].items()})
    structure_item("image_occurrence_count",len(reference["images"]),len(actual["images"]))
    structure_item("device_clause_counts",dict(Counter(r["device"] for r in reference["clauses"])),dict(Counter(r["device"] for r in actual["clauses"])))
    layout_report_path=str(Path(layout_report).resolve()) if isinstance(layout_report,(str,Path)) else None
    layout_report_sha256=_sha(layout_report) if layout_report_path else None
    if isinstance(layout_report,(str,Path)):layout_report=json.loads(Path(layout_report).read_text())
    if layout_report is not None and layout_report_sha256 is None:
        layout_report_sha256=hashlib.sha256(json.dumps(layout_report,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    bound=False
    if layout_report:
        source=layout_report.get("source",{});pdf=Path(source.get("pdf","/nonexistent"))
        bound=(source.get("docx_sha256")==actual["sha256"] and pdf.is_file() and source.get("pdf_sha256")==_sha(pdf))
        if not bound:blockers.append(dict(code="layout_provenance_invalid",item_id="layout",message="检查报告未绑定当前DOCX和实际PDF SHA"))
        if layout_report.get("summary",{}).get("errors",0) or layout_report.get("summary",{}).get("run_errors",0):blockers.append(dict(code="check_execution_error",item_id="layout",message="版式检查存在执行异常"))
        for r in layout_report.get("results",[]):
            if r.get("status")=="error":blockers.append(dict(code="check_execution_error",item_id=r.get("id","layout"),message=r.get("message","检查执行异常")))
            elif bound and r.get("passed") is False:
                blockers.append(dict(code="reported_layout_failure",item_id=r.get("id","layout"),message=r.get("message","当前PDF仍有实际版式失败")))
    check_results={r.get("id"):r for r in (layout_report or {}).get("results",[])}
    for key in LAYOUT_REQUIRED:
        r=check_results.get(key,{})
        status="match" if self_control else "match" if bound and r.get("status")=="passed" and r.get("passed") is True else "mismatch" if bound and r.get("passed") is False else "pending"
        add("pdf_layout","layout",key,status,"需当前DOCX/PDF绑定的真实检查结果；NA/缺报告不算通过",basis="accepted_reference_identity" if self_control else "hash_bound_pdf_check")
    diag=(layout_report or {}).get("diagnostics",{}).get("caption_page_mismatch",{})
    add("pdf_layout","layout","caption_same_page","match" if self_control or (bound and diag.get("evaluated") is True and diag.get("count")==0) else "mismatch" if bound and diag.get("count",0)>0 else "pending","图片与图题须逐图验证同页",basis="accepted_reference_identity" if self_control else "hash_bound_pdf_check")
    toc=None
    if bound and not self_control:
        from verify_toc import verify
        toc=verify(pdf)
    add("pdf_layout","layout","toc_all_headings","match" if self_control or (toc and toc.get("passed") and toc.get("n_toc")==toc.get("n_match")==len(reference["headings"]) and toc.get("n_toc",0)>0) else "pending" if toc is None else "mismatch","目录须实际逐条覆盖完整V8标题，不允许0条自通过",basis="accepted_reference_identity" if self_control else "current_pdf_toc_verification")

    budgets={"requirement":12,"numeric_units":5,"star":3,"response":23,"verdict":8,"brand_model":4,"business":15,"image":12,"proof":4,"trace":4,"structure":6,"pdf_layout":4}
    group_counts=Counter(u["group"] for u in units)
    for group,budget in budgets.items():
        if not group_counts[group]:
            # Real V8 has every group. Fail closed for incomplete fixtures or
            # an unsupported reference rather than renormalizing other points.
            add(group,next(k for k in CATEGORIES if group in ({"requirements":("requirement","numeric_units","star"),"technical":("response","verdict","brand_model"),"business":("business",),"evidence":("image","proof","trace"),"layout":("structure","pdf_layout")}[k])),"reference_scope","error","参考标准缺少该评分组，不能缩小分母")
            group_counts[group]=1
    for u in units:
        u["max_points"]=budgets[u["group"]]/group_counts[u["group"]]
        u["earned_points"]=u["max_points"] if u["status"] in ("match","reviewed_match") else 0.0
        if u["mandatory"] and u["status"] in ("pending","missing","unmatched","error"):
            blockers.append(dict(code="mandatory_unverified",item_id=u["id"],message=u["reason"]))
    unused_reviews=set(reviews)-{u["id"] for u in units}
    if unused_reviews:raise ValueError(f"人工复核item_id不属于当前完整标准：{sorted(unused_reviews)}")
    if extra_clauses:blockers.append(dict(code="unmatched_candidate_clauses",item_id="technical",message=f"候选另有{len(extra_clauses)}条未建立严格对应的条款"))
    if any(PENDING.search(p["text"]) for p in actual["paragraphs"]):blockers.append(dict(code="unresolved_body_placeholder",item_id="business",message="候选正文仍含待确认字段"))
    total=sum(u["earned_points"] for u in units)
    if total<99-1e-9:blockers.append(dict(code="score_below_99",item_id="total",message="固定分母复现分低于99"))
    categories=[]
    for key,(name,weight) in CATEGORIES.items():
        selected=[u for u in units if u["category"]==key]
        categories.append(dict(id=key,name=name,max_points=weight,earned_points=round(sum(u["earned_points"] for u in selected),6),reference_items=len(selected),matched_items=sum(u["status"] in ("match","reviewed_match") for u in selected)))
    generation=None
    meta_path=Path(candidate_docx).resolve().parent/"build_meta.json"
    if meta_path.exists():
        meta=json.loads(meta_path.read_text());generation={"status":meta.get("status"),"ready":meta.get("recognition_gate",{}).get("ready"),"scope":"仅转述生成器门槛；复现评分不替代正式生成就绪审核"}
    return {"schema_version":VERSION,"purpose":"project_v8_reproduction_acceptance_not_official_tender_score","reference_is_full_score":True,
            "reference":{"path":str(reference["path"]),"sha256":reference["sha256"],"clauses":len(reference["clauses"]),"devices":len(reference["devices"])},
            "candidate":{"path":str(actual["path"]),"sha256":actual["sha256"]},"accepted_reference_identity":self_control,
            "score":round(total,6),"max_score":100,"categories":categories,
            "coverage":{"reference_items":len(units),"matched_items":sum(u["status"] in ("match","reviewed_match") for u in units),"pending_items":sum(u["status"]=="pending" for u in units),"unmatched_items":sum(u["status"]=="unmatched" for u in units),"verified_fraction":sum(u["status"] in ("match","reviewed_match") for u in units)/len(units),"reference_clauses":len(reference["clauses"]),"strictly_aligned_clauses":len(aligned),"candidate_extra_unaligned_clauses":len(extra_clauses)},
            "blocked_99":bool(blockers),"blockers_99":blockers,"generation_readiness":generation,"items":units,"deductions":[dict(u,lost_points=round(u["max_points"]-u["earned_points"],8)) for u in units if u["status"] not in ("match","reviewed_match")],"explicit_reference_exclusions":exclusions,
            "layout_evaluation":{"report_path":layout_report_path,"report_sha256":layout_report_sha256,"source":(layout_report or {}).get("source"),"source_binding_valid":bound,"report_digest_basis":"file_bytes" if layout_report_path else "canonical_json" if layout_report is not None else None},
            "evidence_chain_evaluation":evidence_chain if evidence_chain is not None else {'evaluated':False,'error':chain_error,'reason':'没有足够的同次构建机器证据或为阳性对照自比较'},
            "business_alignment_evaluation":business_alignment,
            "image_equivalence_evaluation":image_equivalence,
            "limitations":["得分衡量本项目对满分V8的复现程度，不是招标官方评标得分。","文本不同且不能机器判等的内容为pending；未冒称人工确认。","阳性对照自比较的外部来源及版式依据明确记为accepted_reference_identity，不伪造检查报告。"]}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate",required=True,type=Path);parser.add_argument("--reference",required=True,type=Path)
    parser.add_argument("--work-dir",type=Path);parser.add_argument("--layout-report",type=Path);parser.add_argument("-o","--output",required=True,type=Path)
    args=parser.parse_args(argv)
    try:report=score(args.candidate,args.reference,work_dir=args.work_dir,layout_report=args.layout_report)
    except Exception as exc:
        parser.exit(2,f"评分失败（未产出有效得分）：{type(exc).__name__}: {exc}\n")
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:report[k] for k in ("score","coverage","blocked_99")},ensure_ascii=False))
    return 1 if report["blocked_99"] else 0


if __name__=="__main__":raise SystemExit(main())

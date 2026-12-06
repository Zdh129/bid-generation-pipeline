"""r4 修复：偏离结论按「设备序号 + 行序」稳定唯一键对位，并在生成前、生成后各做一次逐行断言。

r3 问题根因：生成器用 f"P{seq:02d}-{n}" 当键，而判定文件的 id 是 P{seq:02d}-{行序 index}；
n 是招标原文条款号（含 "12.1" 这类子号，也会在同一设备内重复，如 P07 有两个 3），二者在 77 行上不同，
其中 45 行取到了错误判定或取不到（回退为「无证据待确认」）。
r4 键：(device_seq, index)，index = 该设备参数表中的行序（1 起）。判定规则与判定文件均未改动。
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JUDGE_JSON = ROOT / "work" / "deviation_judgements.json"
TEXT_MAX = 220  # 与 r3 表格截断长度一致


class VerdictJoinError(AssertionError):
    pass


def _norm(s: str) -> str:
    return " ".join((s or "").split())


def load_judgement_index() -> dict[tuple[int, int], dict]:
    data = json.loads(JUDGE_JSON.read_text(encoding="utf-8"))
    by_dev = defaultdict(list)
    for j in data["judgements"]:
        by_dev[int(j["device_seq"])].append(j)
    idx = {}
    for seq, js in by_dev.items():
        for k, j in enumerate(js, 1):
            key = (seq, k)
            if key in idx:
                raise VerdictJoinError(f"判定键重复 {key}")
            idx[key] = j
    return idx


def stable_key(seq: int, p: dict, row_no: int) -> tuple[int, int]:
    """稳定唯一键：设备序号 + 参数在设备内的行序。devices.json 自带 index 时必须与行序一致。"""
    if p.get("index") is not None and int(p["index"]) != row_no:
        raise VerdictJoinError(f"设备 {seq} 第 {row_no} 行 index={p['index']} 与行序不一致")
    return (int(seq), row_no)


def build_param_rows(devices: list[dict], cite_evidence, *, judgement_index=None) -> tuple[dict[int, list[tuple]], list[dict]]:
    """返回 {seq: rows}，rows=(序号, 参数文本, 结论, 证据)；同时返回对位记录 join_log。
    生成前断言：每行参数文本与判定文件 req_text 完全一致，否则抛 VerdictJoinError。"""
    idx = judgement_index if judgement_index is not None else load_judgement_index()
    used = set()
    out, join_log, errors = {}, [], []
    for d in devices:
        seq = int(d["seq"])
        rows = []
        for row_no, p in enumerate(d.get("params") or [], 1):
            key = stable_key(seq, p, row_no)
            j = idx.get(key)
            if j is None:
                errors.append(f"{key} 无判定")
                continue
            if _norm(j["req_text"]) != _norm(p["text"]) or str(j.get("param_n")) != str(p.get("n")):
                errors.append(f"{key} 参数文本/条款号与判定不一致：{p.get('n')} vs {j.get('param_n')}")
                continue
            used.add(key)
            star = "★" if p.get("star") else ""
            verdict = j.get("verdict") or "无证据待确认"
            ev = cite_evidence(j)
            rows.append((f"{star}{p['n']}", p["text"][:TEXT_MAX], verdict, ev))
            join_log.append({"key": f"{seq}#{row_no}", "judgement_id": j["id"], "clause_n": str(p.get("n")),
                             "r3_key": f"P{seq:02d}-{p.get('n')}", "verdict": verdict,
                             "v8": j.get("v8_deviation"), "req_text": p["text"],
                             "evidence": j.get("evidence") or [], "evidence_citation": ev})
        out[seq] = rows
    missing = set(idx) - used
    if missing:
        errors.append(f"判定文件中有 {len(missing)} 条未被使用：{sorted(missing)[:5]}")
    if errors:
        raise VerdictJoinError("偏离结论对位失败：" + "；".join(errors[:10]))
    return out, join_log


def audit_docx_param_tables(docx_path: Path, devices: list[dict], cite_evidence, *, group_styles=None, judgement_index=None, row_splits=None) -> dict:
    """生成后断言：从 DOCX 读回 45 张参数表，逐行核对 参数文本 / 结论 / 证据 与判定文件一一对应。
    任一行不对应即抛 VerdictJoinError。同时统计与 V8 的一致率（正文实际值）。"""
    from docx import Document
    idx = judgement_index if judgement_index is not None else load_judgement_index()
    doc = Document(str(docx_path))
    quote_tables = [table for table in doc.tables if table.rows and "招标文件要求的设备（技术）参数" in [cell.text.strip() for cell in table.rows[0].cells]]
    if quote_tables:
        if len(quote_tables) != 1:
            raise VerdictJoinError("逐参数报价表应有且仅有一张")
        from project_sections import load_quote_row_splits
        return _audit_quote_table(quote_tables[0], devices, idx, row_splits=load_quote_row_splits() if row_splits is None else row_splits, group_styles=group_styles, require_frozen_segments=judgement_index is not None)
    tables = [t for t in doc.tables
              if len(t.rows) and [c.text.strip() for c in t.rows[0].cells][:4] == ["序号", "招标参数要求", "偏离结论", "引用证据"]]
    devs = [d for d in devices if d.get("params")]
    if len(tables) != len(devs):
        raise VerdictJoinError(f"参数表数量 {len(tables)} ≠ 有参数的设备数 {len(devs)}")
    rows_checked, bad, agree = 0, [], 0
    dist, v8dist = Counter(), Counter()
    disagree = []
    for t, d in zip(tables, devs):
        seq = int(d["seq"])
        body = t.rows[1:]
        if len(body) != len(d["params"]):
            raise VerdictJoinError(f"设备 {seq} 表行数 {len(body)} ≠ 参数数 {len(d['params'])}")
        for row_no, (r, p) in enumerate(zip(body, d["params"]), 1):
            cells = [c.text for c in r.cells]
            j = idx[(seq, row_no)]
            exp = (_norm(p["text"][:TEXT_MAX]), j.get("verdict") or "无证据待确认", _norm(cite_evidence(j)))
            got = (_norm(cells[1]), cells[2].strip(), _norm(cells[3]))
            rows_checked += 1
            if exp != got or _norm(j["req_text"]) != _norm(p["text"]):
                bad.append({"key": f"{seq}#{row_no}", "expected": exp, "got": got})
            dist[got[1]] += 1
            v8 = j.get("v8_deviation")
            v8dist[v8] += 1
            if got[1] == v8:
                agree += 1
            else:
                disagree.append({"key": f"{seq}#{row_no}", "judgement_id": j["id"], "clause_n": str(p.get("n")),
                                 "star": bool(p.get("star")), "docx_verdict": got[1], "v8": v8,
                                 "req_text": p["text"][:60]})
    rep = {"tables": len(tables), "rows_checked": rows_checked, "row_mismatch": len(bad), "bad_rows": bad[:20],
           "docx_agree_v8": agree, "rate": round(agree / rows_checked, 4) if rows_checked else None,
           "docx_verdict_dist": dict(dist), "v8_dist": dict(v8dist), "disagreements": disagree}
    if bad:
        raise VerdictJoinError(f"生成后断言失败：{len(bad)} 行结论/证据与原参数不对应，例 {bad[:2]}")
    return rep


def _audit_quote_table(table, devices, index, row_splits=None, group_styles=None, require_frozen_segments=False):
    """验证语义参数到展示分段的完整覆盖；合计行不作为条款或设备。"""
    from project_sections import quote_data
    headers = [cell.text.strip() for cell in table.rows[0].cells]
    required = ["序号", "招标文件要求的设备（技术）参数", "投标设备（技术）参数", "偏离情况"]
    if len(headers) != 12 or any(label not in headers for label in required):
        raise VerdictJoinError("逐参数报价表列结构不完整")
    columns = {label:headers.index(label) for label in required}
    body = list(table.rows[1:])
    if not body or body[-1].cells[0].text.strip() != "合计（元）":
        raise VerdictJoinError("报价表缺少末尾合计行")
    footer = body[-1]
    if [cell.grid_span for cell in footer._tr.tc_lst] != [9,3] or footer.cells[9].text.strip() != "____":
        raise VerdictJoinError("合计行须按9列与3列合并并保留未报价空栏")
    if any(row.cells[0].text.strip() == "合计（元）" for row in body[:-1]):
        raise VerdictJoinError("报价表内出现重复合计行")
    actual_rows = body[:-1]
    expected_rows,_,mapping = quote_data(devices,index,{}, {}, {'quote_placeholder':'____'}, row_splits or [], return_mapping=True, group_styles=group_styles, require_frozen_segments=require_frozen_segments)
    if len(actual_rows) != len(expected_rows):
        raise VerdictJoinError(f"报价展示参数行数{len(actual_rows)}与输入{len(expected_rows)}不一致")
    bad,disagreements = [],[]
    dist,reference_dist = Counter(),Counter()
    by_semantic = defaultdict(list)
    for row,expected,record in zip(actual_rows,expected_rows,mapping):
        actual = (row.cells[columns['序号']].text.strip(), row.cells[columns['招标文件要求的设备（技术）参数']].text,
                  _norm(row.cells[columns['投标设备（技术）参数']].text),row.cells[columns['偏离情况']].text.strip())
        target = (str(record['device_seq']),expected[4],_norm(expected[5]),expected[6])
        if actual != target:
            bad.append({'display_row':record['display_row'],'source_judgement_id':record['source_judgement_id'],'expected':target,'got':actual})
        # Prefix has already been checked as part of the exact rendered cell.
        # Reconstruct only the original body from its explicit metadata.
        prefix = record.get('display_prefix','')
        body_text = actual[1][len(prefix):] if actual[1].startswith(prefix) else actual[1]
        by_semantic[(record['device_seq'],record['source_parameter_index'])].append((record,body_text))
    agreement = reference_n = semantic_count = 0
    for device in devices:
        seq = int(device['seq'])
        for number,parameter in enumerate(device.get('params') or [None],1):
            key = stable_key(seq,parameter,number) if parameter is not None else (seq,number)
            judgement = index.get(key) or {}
            entries = by_semantic[key]
            original = (parameter or {}).get('text') or '【待确认】'
            if ''.join(text for record,text in entries) != original or (parameter is not None and _norm(judgement.get('req_text')) != _norm(original)):
                bad.append({'key':f'{seq}#{number}','issue':'展示分段未完整覆盖本次原始语义条款'})
            verdict = judgement.get('verdict') or '待确认'
            dist[verdict] += 1
            semantic_count += 1
            reference = judgement.get('v8_deviation')
            if reference is not None:
                reference = '无偏离' if reference == '响应' else reference
                reference_n += 1;reference_dist[reference] += 1
                if verdict == reference:agreement += 1
                else:disagreements.append({'key':f'{seq}#{number}','docx_verdict':verdict,'v8':reference})
    if bad:
        raise VerdictJoinError(f"报价参数逐行断言失败：{len(bad)}行，例{bad[:2]}")
    return {'tables':1,'table_role':'tender_quote','rows_checked':semantic_count,'display_rows_checked':len(actual_rows),'quote_total_rows':1,
            'row_mismatch':0,'bad_rows':[],'docx_agree_v8':agreement if reference_n else None,'v8_reference_n':reference_n,
            'rate':round(agreement/reference_n,4) if reference_n else None,'docx_verdict_dist':dict(dist),'v8_dist':dict(reference_dist),
            'disagreements':disagreements,'display_row_mapping':'quote_row_mapping.json',
            'evidence_mapping':'verdict_join_log.json preserves source judgements and original evidence'}

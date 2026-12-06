"""Freeze source-bound responses for layout-only splits before rendering."""
from copy import deepcopy
import hashlib
import re
import unicodedata


def _text(value):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',str(value or '')))


def _validate_evidence(judgement,row):
    parents=(judgement.get('evidence') or [])+(judgement.get('offered_components') or [])
    keys=('file','page','source_sha256','source_path','source_file')
    snippets=[]
    for evidence in row['evidence']:
        snippet=_text(evidence.get('snippet') or evidence.get('text'))
        matches=[p for p in parents if all(evidence.get(k)==p.get(k) for k in keys)
                 and snippet and snippet in _text(p.get('snippet') or p.get('text'))]
        if not matches:raise ValueError('分段证据不属于父条款的相同来源原句')
        snippets.append(snippet)
    offered=_text(row['offered_text'])
    if offered!='【待确认】' and offered not in ''.join(snippets):
        raise ValueError('分段投标文字无法追溯到该段证据原句')


def validate_segments(judgement, required_sources=None):
    records=judgement.get('display_segments')
    if records is None:return
    if not isinstance(records,list) or len(records)<2:raise ValueError('分段响应必须至少两项')
    text=judgement['req_text'];position=0
    for row in records:
        if not isinstance(row,dict):raise ValueError('分段响应记录须为对象')
        span=row.get('span');piece=row.get('requirement_text')
        if (not isinstance(span,list) or len(span)!=2 or any(not isinstance(x,int) or isinstance(x,bool) for x in span)
                or not isinstance(piece,str) or not piece or span!=[position,position+len(piece)]
                or text[span[0]:span[1]]!=piece or row.get('source_judgement_id')!=judgement['id']
                or row.get('semantic_verdict')!=judgement['verdict']):
            raise ValueError('分段响应与冻结原条款/父结论/字符位置不一致')
        if row.get('verdict') not in {'无偏离','响应','正偏离','负偏离','待确认','无证据待确认'}:
            raise ValueError('分段响应结论非法')
        if not isinstance(row.get('offered_text'),str) or not row['offered_text'].strip() or ('待确认' in row['offered_text'] and row['verdict'] not in {'待确认','无证据待确认'}):
            raise ValueError('缺证分段不得标为已证偏离结论')
        if not isinstance(row.get('evidence'),list) or any(not isinstance(e,dict) for e in row['evidence']):
            raise ValueError('分段响应证据须为对象列表')
        if row['verdict'] not in {'待确认','无证据待确认'} and not row.get('evidence'):
            raise ValueError('已判定分段必须保留证据')
        _validate_evidence(judgement,row)
        if required_sources is not None and row.get('source_binding') not in [
                {k:s.get(k) for k in ('file','source_sha256','page')} for s in required_sources]:
            raise ValueError('分段来源绑定与模型条款不一致')
        position=span[1]
    if position!=len(text):raise ValueError('分段响应未完整覆盖父条款')


def freeze_segments(result, requirements, plans, *, project, resolve_source, source_pages=None):
    from judge_deviations import response_for_segment
    frozen=deepcopy(result)
    by_id={r['id']:r for r in requirements['tech_params']}
    seen=set()
    for plan in plans:
        hits=[r for r in by_id.values() if r['device_seq']==plan.get('device_seq') and r['text']==plan.get('req_text')]
        if len(hits)!=1:raise ValueError('排版分段计划未唯一对应本次招标条款')
        req=hits[0]
        if req['id'] in seen:raise ValueError('排版分段计划重复')
        seen.add(req['id'])
        source_keys=('file','source_sha256','page')
        expected=(plan.get('source_file'),plan.get('source_sha256'),plan.get('source_page'))
        if not any(tuple(s.get(k) for k in source_keys)==expected for s in req.get('sources',[])):
            raise ValueError('分段来源绑定与招标原件不一致')
        source=resolve_source(expected[0])
        if source is None or hashlib.sha256(source.read_bytes()).hexdigest()!=expected[1]:
            raise ValueError('分段原件缺失或SHA变化')
        parts=plan.get('parts')
        if not isinstance(parts,list) or len(parts)<2 or any(not isinstance(p,str) or not p for p in parts) or ''.join(parts)!=req['text']:
            raise ValueError('分段必须完整逐字覆盖父条款')
        row=next(j for j in frozen['judgements'] if j['id']==req['id'])
        binding={'file':expected[0],'source_sha256':expected[1],'page':expected[2]}
        typed=None
        if source_pages is not None:
            from typed_split_parts import build_typed_split_segments,replay_typed_split_segments
            pages=source_pages.get(req['device_seq'],[])
            typed=build_typed_split_segments(req,row,parts,pages,source_binding=binding)
            if typed is not None and not replay_typed_split_segments(req,row,parts,pages,typed,source_binding=binding):
                raise ValueError('分段来源绑定无法从本地完整父凭证重放')
        supplied=row.get('display_segments',[])
        if any(isinstance(segment,dict) and 'typed_split_binding' in segment for segment in supplied):
            if typed is None or not replay_typed_split_segments(req,row,parts,pages,supplied,source_binding=binding):
                raise ValueError('外来分段来源凭证与本地重放不一致')
        if typed is not None:
            row['display_segments']=typed
            validate_segments(row,req.get('sources',[]))
            continue
        records=[];position=0
        for piece in parts:
            decision=response_for_segment(row,piece,positive_as_no_deviation=(project.get('deviation_policy') or {}).get('positive_as_no_deviation') is True)
            records.append({**decision,'requirement_text':piece,'span':[position,position+len(piece)],
                            'source_binding':{'file':expected[0],'source_sha256':expected[1],'page':expected[2]}})
            position+=len(piece)
        row['display_segments']=records
        validate_segments(row)
    for row in frozen['judgements']:
        if row.get('id') not in seen and any(isinstance(segment,dict) and 'typed_split_binding' in segment
                for segment in row.get('display_segments',[])):
            raise ValueError('来源绑定分段缺少本次已核官方拆分计划')
    return frozen


def display_segment(judgement, piece, span):
    validate_segments(judgement)
    matches=[r for r in judgement.get('display_segments',[]) if r['span']==span and r['requirement_text']==piece]
    if len(matches)!=1:raise ValueError('缺少唯一冻结分段响应，请重新model或judge')
    return deepcopy(matches[0])

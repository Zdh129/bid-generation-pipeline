"""STAGED: one closed sensitivity-offset scalar in the same explicit load domain.

No generic sensitivity keyword, unit conversion, threshold substitution, source
concatenation or reference answer is used. The public source body stays actual.
"""
from __future__ import annotations
import hashlib,json,re
from source_claims import _page_receipt,_IDENTITY
from source_field_projection import _unsafe_scope
_TOKEN=object();_KEY='_verified_sensitivity_scalar_receipt';_RAW='_sensitivity_scalar_original_page_text'
_ROLES=('source_column','offered_column','_verified_offered_column_receipt')
_PUNCT=str.maketrans({'（':'(','）':')','：':':'})
_SERIAL=re.compile(r'^\s*★?\s*(?P<n>\d+)(?:、|[.．](?![\d.．]))\s*')
_MODEL=re.compile(r'(?m)^\s*(?:设备|投标)?型号\s*[:：]\s*([^\r\n]+)')
_REQUEST=re.compile(r'灵敏度偏移\(标称加载下\):(?P<op>≤|<=|不大于|不超过|不高于)(?P<value>\d+(?:\.\d+)?)mg')
_SOURCE=re.compile(r'灵敏度偏移\(标称加载下\):(?P<value>\d+(?:\.\d+)?)mg')
_PARENT=re.compile(r'(?:^|\n)\s*(?:★?\d+[、.．]\s*)?(?:(?:(?:以下(?:各项|参数|数据|性能|功能)?|本页(?:参数|数据|性能|功能)?)(?:均为|均|为|仅为)?\s*)?(?:典型|示例|样例)(?:数据|值|参数|性能|功能)?|样品条件|载荷条件|测试条件|测量条件|环境条件|适用条件)\s*[:：]')
_RETROACTIVE=re.compile(r'(?:以上|前述|本页|本节|本表)[^\n。；;]{0,35}(?:典型|示例|样例|仅供参考|选配|不提供|未提供)')


class LocalSensitivityScalarReceipt(str):
    __slots__=()
    def __new__(cls,value,token=None):
        if token is not _TOKEN:raise TypeError('Closed local source replay required')
        return str.__new__(cls,value)
    def metadata(self):return json.loads(self)
    def __deepcopy__(self,memo):return self


def _sha(text):return hashlib.sha256(text.encode()).hexdigest()
def _json(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def _key(text):return re.sub(r'\s+','',text.translate(_PUNCT)).rstrip('。；;.')
def _req(requirement):return requirement.get('text',requirement.get('req_text','')) if isinstance(requirement,dict) else requirement

def _authority(page,*,candidate=True):
    if not isinstance(page,dict) or page.get('_projection_source_page') or any(k in page for k in _ROLES):return None
    if candidate and (page.get('kind')!='confirm' or type(page.get('page'))is not int or page['page']!=1):return None
    if any('偏离'in str(page.get(k,'')) for k in ('file','source_file','source_path')):return None
    return _page_receipt(page)


def _part(raw,a,b,role):return {'role':role,'span':[a,b],'raw_text':raw[a:b]}
def _atom(raw,a,b,literal,role):
    positions=[i for i in range(a,b) if not raw[i].isspace()];compact=''.join(raw[i].translate(_PUNCT)for i in positions)
    hits=list(re.finditer(re.escape(_key(literal)),compact))
    if len(hits)!=1:return None
    hit=hits[0];return _part(raw,positions[hit.start()],positions[hit.end()-1]+1,role)


def sensitivity_scalar_candidates(requirement,page,*,all_pages=None):
    req=_req(requirement)
    if not isinstance(req,str):return []
    wanted=_REQUEST.fullmatch(_key(req))
    if wanted is None:return []
    # Numeric spellings and the contiguous lower-case SI symbol are literal.
    if not re.search(re.escape(wanted['value'])+r'\s*mg(?![A-Za-z])',req):return []
    authority=_authority(page)
    if not authority:return []
    if isinstance(requirement,dict) and requirement.get('device_seq')is not None:
        if type(requirement['device_seq'])is not int or requirement['device_seq']!=page['device_seq']:return []
    pages=list(all_pages)if all_pages is not None else [page]
    related=0;seen=set()
    for other in pages:
        if other.get('device_seq')!=page['device_seq']or not _authority(other,candidate=False):continue
        identity=tuple(other.get(k)for k in _IDENTITY)+(_sha(other['text']),)
        if identity in seen:continue
        seen.add(identity);related+=_key(other['text']).count('灵敏度偏移')
    if related!=1:return []
    raw=page['text'];models=list(_MODEL.finditer(raw))
    if len(models)!=1:return []
    if _RETROACTIVE.search(re.sub(r'[ \t]+','',raw)):return []
    lines=[m for m in re.finditer(r'[^\r\n]+',raw)if m[0].strip()];claims=[]
    for i,line in enumerate(lines):
        prefix=_SERIAL.match(line[0])
        if not prefix:continue
        start=line.start()+prefix.end();body=raw[start:line.end()].strip().rstrip('。；;.').rstrip();start=raw.index(body,start,line.end());end=start+len(body)
        actual=_SOURCE.fullmatch(_key(body))
        if actual is None or actual['value']!=wanted['value']:continue
        numeric=re.search(r'(?P<value>'+re.escape(actual['value'])+r')\s*(?P<unit>mg)(?![A-Za-z])',body)
        if not numeric:continue
        parent=raw[:line.start()];screened=re.sub(r'[ \t]+','',parent)
        if (_unsafe_scope(parent)or _unsafe_scope(screened)or _PARENT.search(screened)
                or _unsafe_scope(body)or models[0].end()>line.start()):continue
        if i+1>=len(lines):continue
        following=lines[i+1];next_prefix=_SERIAL.match(following[0])
        if (not next_prefix or int(next_prefix['n'])!=int(prefix['n'])+1
                or not re.search(r'[:：]',following[0][next_prefix.end():])
                or re.search(r'以上|前述|备注|说明|条件',following[0][next_prefix.end():])):continue
        parts=[_part(raw,start,end,'complete_original_sensitivity_field')]
        for literal,role in [('灵敏度偏移','metric_object'),('标称加载下','explicit_same_load_qualifier')]:
            atom=_atom(raw,start,end,literal,role)
            if atom is None:break
            parts.append(atom)
        else:
            parts.extend([_part(raw,start+numeric.start('value'),start+numeric.end('value'),'actual_numeric_literal'),
                          _part(raw,start+numeric.start('unit'),start+numeric.end('unit'),'actual_unit_literal')])
            graph={'type':'sensitivity_offset_scalar_same_explicit_load',
                'metric_literal':'灵敏度偏移','source_load_literal':'标称加载下','requested_load_literal':'标称加载下',
                'source_relation':'=','source_value_literal':actual['value'],'requested_value_literal':wanted['value'],
                'source_unit_literal':'mg','requested_unit_literal':'mg','requested_relation':'<=',
                'bound_scope':'same_declared_nominal_load_metric','actual_and_target_literals_identical':True,
                'logic':'Within the identical explicit nominal-load domain, x=v entails x<=v.',
                'no_missing_load_empty_load_typical_or_general_sensitivity_substitution':True,
                'unit_case_conversion':False,'numeric_conversion_or_threshold_replacement':False,
                'does_not_approve_repeatability_or_other_metrics':True}
            proof={'protocol':'typed_sensitivity_same_load_v1','rule':'closed_sensitivity_offset_same_load_mg',
                **{k:page.get(k)for k in _IDENTITY},'page_text_sha256':authority['page_text_sha256'],
                'requirement_key':_key(req),'source_span':[start,end],'source_span_basis':'verified_physical_page_text',
                'raw_quote':raw[start:end],'complete_declaration_span':[line.start(),line.end()],
                'claimed_body':body,'parts':parts,'parent_context':{'span':[0,line.start()],'text':parent,'text_sha256':_sha(parent)},
                'following_boundary':{'span':list(following.span()),'text':following[0]},
                'source_model_context':{'span':list(models[0].span()),'raw_quote':models[0][0],'not_a_project_model_approval':True},
                'semantic_graph':graph,'authority_receipt':authority,
                'full_object_load_literal_value_unit_AND_verified':True,
                'original_actual_point_retained_in_public_raw_and_graph':True}
            claims.append({**page,'text':body,'context_score':110,'literal_clause_match':True,_RAW:raw,
                           _KEY:LocalSensitivityScalarReceipt(_json(proof),_TOKEN)})
    return claims if len(claims)==1 else []


def sensitivity_scalar_receipt(candidate):
    if not isinstance(candidate,dict)or not isinstance(candidate.get(_KEY),LocalSensitivityScalarReceipt):return None
    try:
        raw=candidate[_RAW];page={**candidate,'text':raw};authority=_authority(page)
        if not authority:return None
        proof=candidate[_KEY].metadata()
        if (proof.get('protocol')!='typed_sensitivity_same_load_v1'or proof.get('claimed_body')!=candidate.get('text')
                or _json(proof['authority_receipt'])!=_json(authority)
                or any(_json(proof.get(k))!=_json(candidate.get(k))for k in _IDENTITY)
                or raw[slice(*proof['source_span'])]!=proof['raw_quote']):return None
        return proof
    except (KeyError,TypeError,ValueError,OSError,RuntimeError):return None


def replay_sensitivity_scalar(requirement,pages,proof,body):
    if not isinstance(proof,dict)or proof.get('protocol')!='typed_sensitivity_same_load_v1'or body!=proof.get('claimed_body'):return False
    try:expected=_json(proof)
    except (TypeError,ValueError):return False
    pages=list(pages)
    return sum(_json(sensitivity_scalar_receipt(c))==expected for p in pages
               for c in sensitivity_scalar_candidates(requirement,p,all_pages=pages))==1

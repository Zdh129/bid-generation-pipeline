"""Local typed comparisons over independently reviewed source facts.

Source approval and semantic comparison are distinct. No provider JSON, proof
path or approval flag is a capability. Public values come only from source.
"""
from copy import deepcopy
import hashlib,json,re
from source_claims import _page_receipt
from reviewed_source_facts import reviewed_fact_receipts
from source_fact_request_types import parse_requirement,compare_typed_values,parse_sd_source_declaration

_TOKEN=object();PROTOCOL='reviewed_source_fact_match_v1';KEY='_verified_reviewed_fact_match_receipt'
_ID=('file','page','kind','source_file','source_path','source_sha256','device_seq')

def _json(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def _sha(v):return hashlib.sha256(v.encode()).hexdigest()
def _request(req):return req.get('text')if isinstance(req,dict)else req

class LocalSourceFactMatchReceipt(str):
 def __new__(cls,v,token=None):
  if token is not _TOKEN:raise TypeError('A current locally reviewed source fact is required')
  return str.__new__(cls,v)
 def metadata(self):return json.loads(self)
 def __deepcopy__(self,memo):return self

def source_fact_match_receipt(candidate):
 if not isinstance(candidate,dict):return None
 receipt=candidate.get(KEY)
 if not isinstance(receipt,LocalSourceFactMatchReceipt):return None
 try:
  p=receipt.metadata();original={**candidate,'text':candidate['_reviewed_fact_original_page_text']}
  if not _page_receipt(original)or any(candidate.get(k)!=p.get(k)for k in _ID):return None
  if candidate.get('text')!=p['claimed_body']or _sha(original['text'])!=p['page_text_sha256']:return None
  if not any(_json(r.metadata())==_json(p['local_source_fact'])for r in reviewed_fact_receipts(original,all_pages=candidate['_reviewed_fact_context_pages'])):return None
  if p['request_graph']['kind']in {'working_environment_temperature_range','closed_length_phi_annotation'}and _new_role_conflict(
      p['request_graph'],original,candidate['_reviewed_fact_context_pages'],p['local_source_fact']['fact_data'],p['local_source_fact']['source_model_literal']):return None
  return p
 except(KeyError,TypeError,ValueError,OSError):return None

def _other_source_conflict(request,page,pages,fact):
 """Other verified pages may withdraw a claim, never supply missing atoms."""
 from explicit_document_scope import explicit_document_scope_limits
 from technical_response import negated_claim_context
 kind=request['kind'];raw=fact['source_field']['raw_text']
 label={'drying_temperature_range':'干燥温度范围','sample_bound_repeatability_sd':'重复性','humidity_control_range':'控湿范围'}[kind]
 for other in pages:
  if not _page_receipt(other)or other.get('device_seq')!=page.get('device_seq'):continue
  if (other.get('source_sha256')==page.get('source_sha256')and other.get('page')!=page.get('page')):
   if any(q.get('scope_target')!='current_physical_page'for q in explicit_document_scope_limits(other['text'])):return True
  for line in other['text'].splitlines():
   labels=('控湿范围','湿度控制范围')if kind=='humidity_control_range'else(label,)
   matched_label=next((name for name in labels if name in line),None)
   if matched_label is None:continue
   if negated_claim_context(matched_label,line):return True
   value=re.sub(r'^\s*★?\d+[、.．]\s*','',line).strip()
   if kind=='sample_bound_repeatability_sd':
    parsed=parse_sd_source_declaration(value)
    if not parsed or compare_typed_values(request,parsed)is None:continue
    if other.get('source_sha256')!=page.get('source_sha256')or other.get('page')!=page.get('page')or value!=raw:
     if parsed['value_literal']!=fact['value']['value_literal']:return True
   elif kind=='drying_temperature_range'and value.startswith('干燥温度范围'):
    # Only an explicit same-object complete interval can conflict here.
    interval=re.match(r'干燥温度范围[:：]([-+]?\d+(?:\.\d+)?)[-~～—–－]([-+]?\d+(?:\.\d+)?)(℃|°C)(?:[，,;；。]|$)',value)
    if interval and (interval[1],interval[2])!=(fact['value']['lower_literal'],fact['value']['upper_literal']):return True
   elif kind=='humidity_control_range':
    interval=re.fullmatch(r'(?:控湿范围|湿度控制范围)[:：]([-+]?\d+(?:\.\d+)?)(?:%RH|%)?[-~～—–－]([-+]?\d+(?:\.\d+)?)%RH[;；。]?',value)
    if interval and (interval[1],interval[2])!=(fact['value']['lower_literal'],fact['value']['upper_literal']):return True
 return False

def _same_model_scope(other,page,pages,source_model):
 """Other models cannot provide or withdraw this model's positive atoms."""
 if other.get('source_sha256')==page.get('source_sha256'):return True
 related=[p for p in pages if _page_receipt(p)and p.get('device_seq')==page.get('device_seq')
  and p.get('source_sha256')==other.get('source_sha256')and p.get('source_file')==other.get('source_file')]
 models={m[1]for p in related for m in re.finditer(r'(?:投标|设备|仪器|产品)?型号\s*[:：]\s*([^\s，,;；。]+)',p['text'])}
 family=source_model.split('-',1)[0]
 models.update(m[0]for p in related for m in re.finditer(r'(?<![A-Za-z0-9_-])'+re.escape(family)+r'-[A-Za-z0-9_-]+(?![A-Za-z0-9_-])',p['text']))
 return not models or source_model in models

def _new_role_conflict(request,page,pages,fact,source_model):
 """Only rejection. Other pages never complete a new role's source graph."""
 from explicit_document_scope import explicit_document_scope_limits
 from technical_response import negated_claim_context
 from inventory_fact_matching import _optional_object_lines
 from source_fact_request_types import _N
 kind=request['kind'];raw=fact['source_field']['raw_text']
 labels=('工作环境温度','工作环境')if kind=='working_environment_temperature_range'else(request['label'],)
 for other in pages:
  if not _page_receipt(other)or other.get('device_seq')!=page.get('device_seq')or not _same_model_scope(other,page,pages,source_model):continue
  if _optional_object_lines(other['text'],labels):return True
  own=other.get('source_sha256')==page.get('source_sha256')
  if any((own and q.get('scope_target')!='current_physical_page')or any(label in other['text']for label in labels)
         for q in explicit_document_scope_limits(other['text'])):return True
  for line in other['text'].splitlines():
   if not any(label in line for label in labels):continue
   if any(negated_claim_context(label,line)for label in labels if label in line):return True
   value=re.sub(r'^\s*★?\d+[、.．]\s*','',line).strip()
   compact=re.sub(r'\s+','',value)
   if kind=='closed_length_phi_annotation':
    # A marker-free same-label source may withdraw a conflicting count/value,
    # but is never fed into the ordinary positive numeric parser.
    point=re.fullmatch(re.escape(request['label'])+r'[:：][ΦФφф]?('+_N+r')(μm|µm|mm|cm|m)((?:[（(][^()（）]+[）)])*)[。;；]?',compact)
    source=fact['source_values_literal']
    if point and (point[1],point[2],point[3].translate(str.maketrans({'（':'(','）':')'})))!=(source['value'],source['unit'],'('+source['condition']+')'if source['condition']is not None else''):return True
   else:
    interval=re.match(r'(?:工作环境温度[:：]|工作环境[:：]温度[:：]?)('+_N+r')[-~～—–－]('+_N+r')(℃|°C)(?:[，,;；。]|$)',compact)
    if interval and (interval[1],interval[2],interval[3])!=(fact['value']['lower_literal'],fact['value']['upper_literal'],fact['value']['unit_literal']):return True
    rh=re.search(r'湿度('+_N+r')%RH以下',compact)
    expected=fact['explicit_conditions'][0]
    if interval and rh and rh[1]!=expected['limit_literal']:return True
 return False

def source_fact_match_candidates(requirement,page,*,all_pages=None):
 text=_request(requirement);requested=parse_requirement(text)
 if isinstance(requirement,dict)and (requirement.get('needs_review')is True
     or 'device_seq'in requirement and (type(requirement['device_seq'])is not int or requirement['device_seq']!=page.get('device_seq'))):return []
 if not requested or not isinstance(all_pages,(list,tuple)):return []
 if not _page_receipt(page)or any(k in page for k in ('source_column','offered_column','_verified_offered_column_receipt','_projection_source_page')):return []
 result=[]
 for local in reviewed_fact_receipts(page,all_pages=all_pages):
  m=local.metadata();fact=m['fact_data'];comp=compare_typed_values(requested,m['parsed_source'])
  if not comp or m['source_scope_qualifications']:continue
  new_role=requested['kind']in {'working_environment_temperature_range','closed_length_phi_annotation'}
  if (_new_role_conflict(requested,page,all_pages,fact,m['source_model_literal'])if new_role else _other_source_conflict(requested,page,all_pages,fact)):continue
  raw=fact['source_field']['raw_text'];kind=requested['kind']
  if kind=='humidity_control_range':
   # Header-bound RH, never the wrong prose temperature label. Environment is
   # explicitly public as well as retained in the permanent source graph.
   body='控湿范围：'+m['parsed_source']['lower_literal']+'%-'+m['parsed_source']['upper_literal']+'%RH'
   for context in m['source_operating_context_parts']:
    body+='；'+re.sub(r'^\s*★?\d+[、.．]\s*','',context['raw_text']).strip()
  else:body=raw
  proof={'protocol':PROTOCOL,'rule':comp['typed_rule'],**{k:page.get(k)for k in _ID},
   'source_span':deepcopy(fact['source_field']['span']),'source_span_basis':'physical_source_page_text',
   'raw_quote':raw,'claimed_body':body,'page_text_sha256':_sha(page['text']),
   'parent_context':deepcopy(fact['parent_context']),'following_boundary':deepcopy(fact['following_context']),
   'local_source_fact':m,'request_graph':requested,'source_graph':deepcopy(m['parsed_source']),
   'comparison':comp,'semantic_approval_from_source_review':False,'source_values_conditions_and_independent_properties_retained':True,
   'operating_context_parts':deepcopy(m['source_operating_context_parts'])}
  candidate={**page,'text':body,'context_score':125,'literal_clause_match':True,
   '_source_scope_text':page['text'],'_reviewed_fact_original_page_text':page['text'],
   '_reviewed_fact_context_pages':tuple(all_pages),KEY:LocalSourceFactMatchReceipt(_json(proof),_TOKEN)}
  # A valid source-only review does not erase supply/role/negative parent scope.
  from technical_response import bind_document_scope_candidates,source_only_limitations
  bound=bind_document_scope_candidates([candidate],all_pages)[0]
  if source_only_limitations(text,bound)[0]:continue
  result.append(bound)
 return result

def replay_source_fact_match(requirement,pages,proof,body):
 if not isinstance(proof,dict)or proof.get('protocol')!=PROTOCOL or proof.get('claimed_body')!=body:return False
 try:
  return any(_json(source_fact_match_receipt(c))==_json(proof)and c['text']==body
   for p in pages for c in source_fact_match_candidates(requirement,p,all_pages=pages))
 except(KeyError,TypeError,ValueError,OSError):return False


def source_fact_request_present(requirement,pages):
 """A scope marker for mandatory local rejudge, never an approval receipt."""
 requested=parse_requirement(_request(requirement))
 if not requested:return False
 return any(r.metadata()['parsed_source']['kind']==requested['kind']
  for page in pages for r in reviewed_fact_receipts(page,all_pages=pages))

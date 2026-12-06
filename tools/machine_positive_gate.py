"""One per-freeze authority boundary for machine positive judgements.

No source/parser/reference I/O is performed here. The pipeline supplies current
local requirements and a local judge callback. Serialized flags/receipts are
never capabilities. Review records authorize verdicts only, never new bodies.
"""
from copy import deepcopy
from itertools import product
import hashlib,json

POSITIVE={'无偏离','正偏离','响应'}
DISPLAY_FLAGS=('allow_field_display','allow_response_normalization','allow_supported_display','allow_complete_bound_display')
CONTROL_FIELDS={'source_claim_replay','source_display_binding','machine_positive_authorization',
 'reviewed_decision','review_application','review_checks','deviation_policy_applied','r7_rule','r7_note','r10_excluded'}
_ID_FIELDS=('id','device_seq','param_n','req_text','star')


def _json(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def _sha(v):return hashlib.sha256(_json(v).encode()).hexdigest()

def sanitize_external_control_fields(row):
 return {k:deepcopy(v)for k,v in row.items()if k not in CONTROL_FIELDS}

def _verdict(value,policy):
 if value=='响应':return '无偏离'
 if value=='正偏离'and policy.get('positive_as_no_deviation')is True:return '无偏离'
 return value

def _evidence(records,*,component=False):
 if not isinstance(records,list):raise ValueError('证据/组成项必须为对象列表')
 out=[]
 for e in records:
  if not isinstance(e,dict):raise ValueError('证据/组成项必须为对象')
  # Ranking is regenerated trace; proof dictionaries are replayed separately.
  # All actual provenance, source text, spans, projections and item order stay.
  out.append({k:v for k,v in e.items()if k not in {'score','verified_source_claim'}})
 return out

def body_projection(row):
 return {'offered_text':row.get('offered_text'),'offered_source_text':row.get('offered_source_text'),
  'evidence':_evidence(row.get('evidence',[])),
  'offered_components':_evidence(row.get('offered_components',[]),component=True),
  'source_conflict':row.get('source_conflict'),'needs_project_confirmation':row.get('needs_project_confirmation')}

def machine_projection(row,policy):
 return {'verdict':_verdict(row.get('verdict'),policy),**body_projection(row)}

class _ValidatedLocalResult:
 __slots__=('owner','identity','machine_sha256','body_sha256','variant')
 def __init__(self,owner,row,policy,variant):
  self.owner=owner;self.identity=row['id'];self.machine_sha256=_sha(machine_projection(row,policy))
  self.body_sha256=_sha(body_projection(row));self.variant=variant

class MachinePositiveSession:
 """Capabilities live only in this freeze invocation, never in input JSON."""
 def __init__(self,requirements,rows,*,fresh_judge,validate_evidence,policy=None):
  if not isinstance(requirements,list)or not isinstance(rows,list):raise ValueError('条款及判定须为对象列表')
  self.requirements={};self.rows={};self.policy=deepcopy(policy or{});self._judge=fresh_judge;self._owner=object();self._cache={};self._validated={};self._validate_evidence=validate_evidence;self._evaluation=None;self._trace={}
  for p in requirements:
   if (not isinstance(p,dict)or type(p.get('id'))is not str or not p['id']or p['id']in self.requirements
       or type(p.get('device_seq'))is not int or p['device_seq']<1 or type(p.get('text'))is not str):raise ValueError('官方条款身份缺失、重复或类型错误')
   self.requirements[p['id']]=deepcopy(p)
  for row in rows:
   if not isinstance(row,dict):raise ValueError('机器判定须为对象')
   identity=row.get('id');p=self.requirements.get(identity)if type(identity)is str else None
   if (not p or identity in self.rows or type(row.get('device_seq'))is not int or row['device_seq']!=p['device_seq']
       or type(row.get('star'))is not bool or row['star']!=p.get('star')
       or _json(row.get('param_n'))!=_json(p.get('param_n'))or row.get('req_text')!=p['text']
       or 'device'in row and row['device']!=p.get('device')
       or 'index'in row and(type(row['index'])is not int or row['index']!=p.get('index'))):raise ValueError('机器判定未知/重复ID或设备、原文、原编号、星标不一致')
   if any(k in row and type(row[k])is not bool for k in ['source_conflict','needs_project_confirmation']):raise ValueError('机器判定冲突/待确认状态须为布尔值')
   self.rows[identity]=row
  if set(self.rows)!=set(self.requirements):raise ValueError('机器判定须唯一完整覆盖本地官方条款')

 def _fresh(self,identity,flags=()):
  flags=tuple(flags)or(True,)*len(DISPLAY_FLAGS);key=(identity,flags)
  if key not in self._cache:
   row=self._judge(self.requirements[identity],dict(zip(DISPLAY_FLAGS,flags)))
   if not isinstance(row,dict):raise ValueError('本地判定未返回对象')
   self._cache[key]=deepcopy(row)
  return self._cache[key]

 def _variants(self,identity):
  # Default first, then base and single display toggles, then the remaining
  # finite combinations. No parameter ID, source ID or typed-protocol branch.
  first=[(True,)*4,(False,)*4]+[tuple(i!=j for i in range(4))for j in range(4)]
  seen=set()
  for flags in first+list(product((True,False),repeat=4)):
   if flags in seen:continue
   seen.add(flags);yield flags,self._fresh(identity,flags)

 def certify_replayed_result(self,row,*,validated_public_body=None):
  """Pipeline calls only after all original/field/semantic replay succeeds.

  Even a replayed proof cannot smuggle fabricated extra evidence or a body:
  it must equal a locally generated legitimate display-stage variant.
  """
  for flags,local in self._variants(row['id']):
   actual=machine_projection(row,self.policy);expected=machine_projection(local,self.policy)
   complete=_json(actual)==_json(expected)
   # A verified historical display recipe may have no public judge flag.
   # Only the pipeline's just-replayed, exactly bound top body can vary here;
   # source body, ALL evidence/components and semantic state still must match.
   locally_bound=(isinstance(validated_public_body,str)and validated_public_body==row.get('offered_text')
     and _json({k:v for k,v in actual.items()if k!='offered_text'})
         ==_json({k:v for k,v in expected.items()if k!='offered_text'}))
   if complete or locally_bound:
    cap=_ValidatedLocalResult(self._owner,row,self.policy,flags);self._validated[row['id']]=cap;return cap
  return None

 def _cap(self,row,*,body_only=False):
  c=self._validated.get(row['id'])
  if type(c)is not _ValidatedLocalResult or c.owner is not self._owner or c.identity!=row['id']:return None
  actual=_sha(body_projection(row))if body_only else _sha(machine_projection(row,self.policy))
  return c if actual==(c.body_sha256 if body_only else c.machine_sha256)else None

 def authorize_machine_positive(self,row):
  if row.get('verdict')not in POSITIVE:return None
  self._validate_evidence(row)
  if not isinstance(row.get('offered_text'),str)or not row['offered_text'].strip():raise ValueError('机器正向判定没有实际响应正文')
  local=self._fresh(row['id'])
  semantic=lambda r:{'verdict':_verdict(r.get('verdict'),self.policy),
    'source_conflict':r.get('source_conflict'),'needs_project_confirmation':r.get('needs_project_confirmation')}
  if _json(semantic(row))!=_json(semantic(local)):
   raise ValueError('机器正向冻结失败：当前完整本地语义有否定、冲突或待确认：'+row['id'])
  c=self._cap(row)
  if c:return {'mode':'validated_local_source_result','variant':list(c.variant)}
  if _json(machine_projection(row,self.policy))==_json(machine_projection(local,self.policy)):
   return {'mode':'fresh_local_machine_result','variant':[True]*4}
  # A locally regenerated earlier display stage can be valid even when that
  # earlier result never had a typed proof. It still needs every provenance,
  # source body and evidence entry to match; flags cannot request this route.
  for flags,alternate in self._variants(row['id']):
   if _json(machine_projection(row,self.policy))==_json(machine_projection(alternate,self.policy)):
    return {'mode':'fresh_local_machine_display_variant','variant':list(flags)}
  raise ValueError('机器正向冻结失败：本地重新判定的结论、正文、来源或全部证据不一致：'+row['id'])

 def evaluate(self,*,project,reviews,source_resolver):
  from decision_engine import evaluate
  result=evaluate(list(self.rows.values()),project=project,reviews=reviews,source_resolver=source_resolver)
  self._evaluation=result
  self._trace={x['id']:deepcopy(x)for x in result['trace']if x.get('type')=='judgement'}
  return result

 def authorize_evaluated_result(self,result):
  if result is not self._evaluation:raise ValueError('只接受本次实际evaluate结果，不接受外来复核轨迹')
  for row in result['judgements']:
   raw=self.rows.get(row.get('id'));trace=self._trace.get(row.get('id'))
   if raw is None or trace is None or row.get('verdict')!=trace.get('final_verdict'):raise ValueError('本次evaluate结果身份或结论被修改')
   application=trace.get('review_application')or{};applied=application.get('applied')is True
   authority=None
   if applied:
    # Only the trace captured from this session's real evaluate call can grant
    # verdict priority. Existing verdict-only reviews never authorize new text.
    self._validate_evidence(raw)
    if (_json(body_projection(row))!=_json(body_projection(raw))
        or not self._cap(raw,body_only=True)and _json(body_projection(raw))!=_json(body_projection(self._fresh(row['id'])))):
     raise ValueError('复核只批准结论，未批准改写正文或来源证据：'+row['id'])
    authority={'mode':'local_review_verdict_only_with_current_source_body'}
   else:
    authority=self.authorize_machine_positive(raw)
    if row.get('verdict')in POSITIVE:
     if not authority:raise ValueError('正向结果无本次本地机器或真实复核授权')
     if (_json(body_projection(row))!=_json(body_projection(raw))
         or _verdict(row['verdict'],self.policy)!=_verdict(raw['verdict'],self.policy)):
      raise ValueError('表达政策不得改写机器正文或来源结论')
   if row.get('verdict')in POSITIVE:
    if not isinstance(row.get('offered_text'),str)or not row['offered_text'].strip():raise ValueError('正向复核不能替代缺失的实际响应正文')
    row['machine_positive_authorization']={'protocol':'local_machine_positive_authorization_v1',
     'mode':authority['mode'],'requirement_id':row['id'],'body_and_evidence_sha256':_sha(body_projection(row)),
     'current_local_machine_sha256':_sha(machine_projection(self._fresh(row['id']),self.policy)),
     'serialized_metadata_is_not_a_reusable_capability':True}
  return result

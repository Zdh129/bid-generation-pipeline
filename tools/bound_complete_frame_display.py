"""Display-only outer proof over a freshly replayed complete source statement."""
from copy import deepcopy
import hashlib,json
from complete_statement_scalar import replay_complete_statement,_frame,_OP
from complete_frame_boundary_proposal import propose_complete_frame_boundary

PROTOCOL='bound_complete_frame_display_v1'
_ID=('file','page','kind','source_file','source_path','source_sha256','device_seq')

def _json(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def _sha(s):return hashlib.sha256(s.encode()).hexdigest()
def _same(a,b):return _json(a)==_json(b)

def original_complete_bound_result(requirement,pages,*,peer_requirements=None):
 from judge_deviations import judge_one,parse_explicit_deviations
 return judge_one(requirement,pages,parse_explicit_deviations(pages),peer_requirements=peer_requirements,
                  allow_complete_bound_display=False)

def normalize_complete_bound_result(requirement,pages,base,*,peer_requirements=None):
 if not isinstance(requirement,dict)or requirement.get('needs_review')is not False:return base
 proposal=propose_complete_frame_boundary(requirement,base)
 if not proposal:return base
 inner=base['verified_source_claim'];source=inner['claimed_body']
 if (not replay_complete_statement(requirement,pages,inner,source)
     or not _same(base,original_complete_bound_result(requirement,pages,peer_requirements=peer_requirements))):return base
 public=proposal['derived_public_body']
 proof={'protocol':PROTOCOL,**{k:inner.get(k)for k in _ID},'source_span':deepcopy(inner['source_span']),
  'source_span_basis':inner.get('source_span_basis','physical_source_page_text'),'page_text_sha256':inner['page_text_sha256'],
  'requirement_key':inner['requirement_key'],'raw_quote':inner['raw_quote'],'claimed_body':public,
  'semantic_approval':False,'semantic_verdict_unchanged':base['verdict'],'base_semantic_result':deepcopy(base),
  'base_source_claim':deepcopy(inner),'base_public_body':base['offered_text'],'base_raw_body':base['offered_source_text'],
  'parent_context':deepcopy(inner['parent_context']),'following_boundary':deepcopy(inner['following_boundary']),
  'display_projection':deepcopy(proposal['display_graph']),
  'no_general_or_worst_case_guarantee':True,'all_original_source_AND_values_units_conditions_and_evidence_retained':True}
 result=deepcopy(base)
 for key in ['evidence','offered_components']:
  for record in result.get(key,[]):
   if _same(record.get('verified_source_claim'),inner):
    record['verified_source_claim']=deepcopy(proof)
    record['source_span']=deepcopy(proof['source_span']);record['source_span_basis']=proof['source_span_basis']
 result.update(offered_text=public,verified_source_claim=proof,
  response_format={'applied':True,'rule':PROTOCOL,'semantic_verdict_unchanged':base['verdict'],
   'source_body_before_display_sha256':_sha(source),'derived_public_body_sha256':_sha(public),
   'only_verified_same_value_nonstrict_operator_inserted':True})
 return result

def replay_bound_complete_display(requirement,pages,proof,body,*,peer_requirements=None):
 if (not isinstance(requirement,dict)or not isinstance(proof,dict)or proof.get('protocol')!=PROTOCOL
     or body!=proof.get('claimed_body')):return False
 try:
  base=original_complete_bound_result(requirement,pages,peer_requirements=peer_requirements)
  row=normalize_complete_bound_result(requirement,pages,base,peer_requirements=peer_requirements)
  return row.get('offered_text')==body and _same(row.get('verified_source_claim'),proof)
 except(KeyError,TypeError,ValueError,OSError):return False


def complete_bound_request_shape(requirement):
 """Classify the official request only; a shape never approves source data."""
 text=requirement.get('text')if isinstance(requirement,dict)else None
 if not isinstance(text,str):return False
 ops=list(_OP.finditer(text))
 if len(ops)!=1:return False
 op=ops[0];hypothetical_point=text[:op.start()]+text[op.end():]
 return _frame(hypothetical_point,text)is not None


def unwrapped_complete_bound_response_matches(requirement,pages,row,*,peer_requirements=None,positive_as_no_deviation=False):
 if not complete_bound_request_shape(requirement):return True
 if (row.get('verified_source_claim')or{}).get('protocol')==PROTOCOL:return True
 if row.get('verdict')not in {'无偏离','正偏离','响应'}:return True
 local=original_complete_bound_result(requirement,pages,peer_requirements=peer_requirements)
 verdict=local['verdict']
 if verdict=='正偏离'and positive_as_no_deviation:verdict='无偏离'
 return (row.get('verdict')==verdict and row.get('offered_text')==local.get('offered_text')
  and row.get('offered_source_text')==local.get('offered_source_text')
  and row.get('source_conflict')==local.get('source_conflict')
  and row.get('needs_project_confirmation')==local.get('needs_project_confirmation'))

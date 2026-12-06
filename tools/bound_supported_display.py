"""Display-only source property wrapper retaining the complete old decision.

The wrapper grants no new semantics. Freeze must reconstruct the old local
judgement, then the property graph, before accepting its changed public body.
"""
from copy import deepcopy
import hashlib,json,re
from source_claims import _IDENTITY
from supported_property_projection import (project_supported_result,property_projection_candidates,
 property_projection_receipt,replay_property_projection,_key)

_PROTOCOL='bound_supported_display_projection_v1'
_TOKEN=object()
_CITED=('file','page','kind','source_file','source_path','source_sha256')

class LocalBoundSupportedDisplayReceipt(str):
 def __new__(cls,value,token=None):
  if token is not _TOKEN:raise TypeError('Local property replay and old semantics required')
  return str.__new__(cls,value)
 def metadata(self):return json.loads(self)
 def __deepcopy__(self,memo):return self


def _json(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def _sha(v):return hashlib.sha256(v.encode()).hexdigest()
def _text(req):return req.get('text',req.get('req_text','')) if isinstance(req,dict) else req

def supported_property_request(requirement):
 req=_text(requirement)
 if not isinstance(req,str):return False
 key=_key(req)
 return (key in {'抗过载保护,可保护称重传感器,防止过载','耐腐蚀外壳,防止刺激性化学物质对传感器的影响',
  '全金属外壳,耐腐蚀,防止刺激性化学物质对传感器的影响'} or bool(re.fullmatch(
  r'重现性:色度\(x,y\)\+/-[0-9]+\.[0-9]+\(去离子水\)',key)))


def _make(requirement,pages,base):
 if (not isinstance(requirement,dict) or not isinstance(base,dict)
     or base.get('req_text')!=requirement.get('text')
     or any(base.get(k)!=requirement.get(k) for k in ['id','device_seq'])
     or requirement.get('needs_review') is True
     or base.get('verdict') not in {'无偏离','正偏离','响应'}
     or any(base.get(k) for k in ['source_conflict','needs_project_confirmation','needs_review'])):return None
 projected=project_supported_result(requirement,pages,base)
 projection=projected.get('verified_property_display')
 if not projection or projected.get('offered_text')==base.get('offered_text'):return None
 if not replay_property_projection(requirement,pages,projection,projection['claimed_body']):return None
 oldraw=base.get('offered_source_text');complete=projection['raw_quote']
 if not isinstance(oldraw,str) or not oldraw:return None
 # The existing citation may omit one final prose stop. Keep that exact
 # citation, while the complete closing declaration remains in the graph.
 if oldraw!=complete and (not complete.startswith(oldraw) or complete[len(oldraw):] not in {'。','；',';'}):return None
 a=projection['source_span'][0];span=[a,a+len(oldraw)]
 same=lambda e: isinstance(e,dict) and all(e.get(k)==projection.get(k) for k in _CITED) and e.get('snippet')==oldraw
 anchors=[i for i,e in enumerate(base.get('evidence',[])) if same(e)]
 components=[i for i,e in enumerate(base.get('offered_components',[])) if same(e) and e.get('text')==oldraw]
 if len(anchors)!=1 or len(components)!=1:return None
 if not any(all(page.get(k)==projection.get(k) for k in _IDENTITY)
     and page['text'][slice(*span)]==oldraw for page in pages):return None
 proof={'protocol':_PROTOCOL,**{k:projection.get(k) for k in _IDENTITY},
  'semantic_approval':False,'requirement_key':_key(requirement['text']),
  'claimed_body':projection['claimed_body'],'raw_quote':oldraw,'source_span':span,
  'source_span_basis':'physical_source_page_text','page_text_sha256':projection['page_text_sha256'],
  'parent_context':deepcopy(projection['parent_context']),'following_boundary':deepcopy(projection['following_boundary']),
  'projection_proof':deepcopy(projection),'base_semantic_result':deepcopy(base),
  'base_semantic_result_sha256':_sha(_json(base)),
  'base_source_claim':deepcopy(base.get('verified_source_claim')),
  'base_public_body':base['offered_text'],'base_raw_body':oldraw,
  'semantic_verdict_unchanged':base['verdict'],'source_and_citation_content_unchanged':True,
  'evidence_anchor_index':anchors[0],'component_anchor_index':components[0],
  'no_new_response_or_source_evidence_approval':True}
 return LocalBoundSupportedDisplayReceipt(_json(proof),_TOKEN)


def apply_supported_property_display(requirement,pages,semantic_result):
 receipt=_make(requirement,pages,semantic_result)
 if receipt is None:return semantic_result
 proof=receipt.metadata();result=deepcopy(semantic_result)
 for key,index in [('evidence',proof['evidence_anchor_index']),('offered_components',proof['component_anchor_index'])]:
  record=result[key][index]
  record.update(verified_source_claim=deepcopy(proof),source_span=proof['source_span'],source_span_basis=proof['source_span_basis'])
 result.update(offered_text=proof['claimed_body'],verified_source_claim=proof,
  response_format={'applied':True,'rule':_PROTOCOL,'semantic_verdict_unchanged':semantic_result['verdict'],
    'previous_body_sha256':_sha(semantic_result['offered_text'])})
 return result


def original_supported_property_result(requirement,pages,*,peer_requirements=None):
 from judge_deviations import judge_one,parse_explicit_deviations
 return judge_one(requirement,pages,parse_explicit_deviations(pages),peer_requirements=peer_requirements,
  allow_supported_display=False)


def replay_bound_supported_display(requirement,pages,proof,body,*,peer_requirements=None):
 if (not isinstance(requirement,dict) or not isinstance(proof,dict) or proof.get('protocol')!=_PROTOCOL
     or proof.get('claimed_body')!=body):return False
 try:
  old=original_supported_property_result(requirement,pages,peer_requirements=peer_requirements)
  fresh=_make(requirement,pages,old)
  return fresh is not None and _json(fresh.metadata())==_json(proof)
 except (KeyError,TypeError,ValueError,OSError,RuntimeError):return False


def unwrapped_supported_property_response_matches(requirement,pages,row,*,peer_requirements=None,positive_as_no_deviation=False):
 """Deleting all display proof must not authorize a focused or fabricated body."""
 if not supported_property_request(requirement):return True
 old=original_supported_property_result(requirement,pages,peer_requirements=peer_requirements)
 verdict=old['verdict']
 if verdict=='正偏离' and positive_as_no_deviation:verdict='无偏离'
 return (row.get('offered_text')==old.get('offered_text') and row.get('offered_source_text')==old.get('offered_source_text')
   and row.get('verdict')==verdict and row.get('source_conflict')==old.get('source_conflict')
   and row.get('needs_project_confirmation')==old.get('needs_project_confirmation'))

"""Pure display proposals over an existing complete same-frame point receipt.

This module performs no I/O, issues no local receipt, and cannot approve a
semantic decision. A production consumer would have to replay the inner local
claim and independently rejudge the unchanged base result before wrapping it.
"""
from copy import deepcopy
import hashlib,json,re
from complete_statement_scalar import _frame

_PROTOCOL='complete_statement_same_literal_scalar_v1'
_ALLOWED={'explicit_named_percentage_property','explicit_named_discrete_count','explicit_named_scalar_field'}

def _json(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def _key(s):return re.sub(r'\s+','',s)
def _sha(s):return hashlib.sha256(s.encode()).hexdigest()

def propose_complete_frame_boundary(requirement,base):
 req=requirement.get('text')if isinstance(requirement,dict)else requirement
 if not isinstance(req,str)or not isinstance(base,dict):return None
 if isinstance(requirement,dict)and (requirement.get('needs_review')is True
    or 'device_seq'in requirement and (type(requirement['device_seq'])is not int or requirement['device_seq']!=base.get('device_seq'))):return None
 if (base.get('verdict')not in {'无偏离','正偏离','响应'}or base.get('source_conflict')is not False
     or base.get('needs_project_confirmation')is not False or base.get('req_text')!=req):return None
 proof=base.get('verified_source_claim')
 if not isinstance(proof,dict)or proof.get('protocol')!=_PROTOCOL:return None
 source=proof.get('claimed_body');graph=proof.get('semantic_graph')
 if (not isinstance(source,str)or proof.get('raw_quote')!=source or base.get('offered_text')!=source
     or base.get('offered_source_text')!=source or proof.get('requirement_key')!=_key(req)):return None
 expected=_frame(source,req)
 if not expected or _json(graph)!=_json(expected):return None
 if (graph['scalar_binding']['role']not in _ALLOWED or graph.get('source_relation')!='='
     or graph.get('target_relation')not in {'>=','<='}
     or graph.get('source_value_literal')!=graph.get('target_value_literal')
     or graph.get('source_unit_literal')!=graph.get('target_unit_literal')
     or graph.get('no_general_or_worst_case_guarantee')is not True
     or graph.get('public_body_keeps_original_point_not_request_bound')is not True):return None
 if sum(_json(e.get('verified_source_claim'))==_json(proof)for e in base.get('evidence',[]))!=1:return None
 if sum(_json(e.get('verified_source_claim'))==_json(proof)for e in base.get('offered_components',[]))!=1:return None
 a,b=graph['source_point_compact_span'];positions=[i for i,c in enumerate(source)if not c.isspace()]
 if (type(a)is not int or type(b)is not int or not 0<=a<b<=len(positions)):return None
 operator=graph['request_relation_literal'];offset=positions[a]
 # Insert only the verified same-value nonstrict relation into source text.
 # Do not copy the requested response or normalize any other source glyph.
 public=source[:offset]+operator+source[offset:]
 if _key(public)!=_key(req)or public[:offset]+public[offset+len(operator):]!=source:return None
 return {'kind':'pure_display_proposal_not_local_authority','runtime_receipt_issued':False,
  'semantic_approval':False,'semantic_verdict_unchanged':base['verdict'],
  'source_body_before_display':source,'derived_public_body':public,'base_source_claim':deepcopy(proof),
  'complete_base_semantic_result':deepcopy(base),'base_result_sha256':_sha(_json(base)),
  'display_graph':{'type':'complete_receipt_same_literal_point_to_nonstrict_boundary',
   'source_relation':'=','target_relation':graph['target_relation'],'same_value_literal':graph['source_value_literal'],
   'same_unit_literal':graph['source_unit_literal'],'inserted_operator_literal':operator,'source_insertion_offset':offset,
   'bound_scope':graph['bound_scope'],'no_general_or_worst_case_guarantee':True,
   'all_AND_members_conditions_materials_and_numeric_literals_retained':True,
   'all_original_numeric_literals':deepcopy(graph['all_original_numeric_literals']),
   'raw_source_and_inner_point_contract_unchanged':True,'no_new_semantic_support_or_threshold_substitution':True},
  'required_production_gates':['fresh_local_inner_claim_replay','fresh_local_base_judge_without_this_display',
   'canonical_base_evidence_and_components_binding','new_outer_receipt_and_freeze_replay',
   'full_ancestor_and_other_source_conflicts_unchanged']}

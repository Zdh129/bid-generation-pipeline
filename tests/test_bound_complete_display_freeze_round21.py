from pathlib import Path
from copy import deepcopy
import sys,hashlib,json
import pytest
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tools'),str(R/'tests'),str(R/'.deps')]
import judge_deviations,bid_pipeline
from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze,save
from test_feature_binding_independent_round11 import rewrite_case
from bound_complete_frame_display import original_complete_bound_result,replay_bound_complete_display
FRAMES=['配备滤波器磁环，具有紫外灭菌功能；温度.转速可编程段数30段。',
 '摇床内胆为圆弧角（R角）304抑菌不锈钢，抑菌效果99.9%，拥有抑菌检测；底部可全方位防水冲洗。']

def setup(case,n=1):
 body=FRAMES[n];value='30段'if n==0 else'99.9%';req=body.replace(value,'≥'+value)
 param=rewrite_case(case,req,'投标型号：MODEL-A\n5、'+body+'\n6、其他参数：明确')
 ps=judge_deviations.load_corpus(case['work']/'att_corpus')[91]
 return param,ps,case['judgement']

@pytest.mark.parametrize('n',[0,1])
def test_default_judge_new_outer_preserves_every_inner_source_fact_and_real_freeze_replays_it(freeze_case,n):
 p,pages,row=setup(freeze_case,n);base=original_complete_bound_result(p,pages);proof=row['verified_source_claim']
 assert row['offered_text']==p['text']and row['offered_source_text']==FRAMES[n]
 assert proof['protocol']=='bound_complete_frame_display_v1'and proof['semantic_approval']is False
 assert proof['base_semantic_result']==base and proof['base_source_claim']==base['verified_source_claim']
 assert proof['base_source_claim']['claimed_body']==FRAMES[n]
 assert proof['base_source_claim']['semantic_graph']['no_general_or_worst_case_guarantee']is True
 assert proof['base_source_claim']['semantic_graph']['public_body_keeps_original_point_not_request_bound']is True
 assert proof['no_general_or_worst_case_guarantee']is True
 assert row['verdict']==base['verdict']and row['source_conflict']==base['source_conflict']
 assert len(row['evidence'])==len(base['evidence'])and len(row['offered_components'])==len(base['offered_components'])
 for key in ['evidence','offered_components']:
  for new,old in zip(row[key],base[key]):assert {k:v for k,v in new.items()if k!='verified_source_claim'}=={k:v for k,v in old.items()if k!='verified_source_claim'}
 assert replay_bound_complete_display(p,pages,proof,row['offered_text'])
 effective=freeze(freeze_case)['clauses'][0]['effective'];assert effective['offered_text']==p['text']and effective['offered_source_text']==FRAMES[n]
 # The original truthful point remains a valid optional public representation.
 assert freeze(freeze_case,base)['clauses'][0]['effective']['offered_text']==FRAMES[n]

@pytest.mark.parametrize('mutation',['all_removed','missing_top','only_old_top','public_only_with_old_proof','new_body','inner_point','inner_no_guarantee','inner_value',
 'whole_base','base_evidence','operator','target_unit','source_span_bool','source_identity','component_quote','outer_no_guarantee','new_semantic','source_bytes'])
def test_forged_whole_mounted_display_or_erased_proof_cannot_freeze(freeze_case,mutation):
 param,pages,row=setup(freeze_case);row=deepcopy(row);proof=deepcopy(row['verified_source_claim'])
 if mutation=='new_body':proof['claimed_body']=proof['claimed_body'].replace('99.9%','100%');row['offered_text']=proof['claimed_body']
 elif mutation=='inner_point':proof['base_source_claim']['claimed_body']=param['text']
 elif mutation=='inner_no_guarantee':proof['base_source_claim']['semantic_graph']['no_general_or_worst_case_guarantee']=False
 elif mutation=='inner_value':proof['base_source_claim']['semantic_graph']['source_value_literal']='100'
 elif mutation=='whole_base':proof['base_semantic_result']['offered_text']=param['text']
 elif mutation=='base_evidence':proof['base_semantic_result']['evidence'][0]['page']=2
 elif mutation=='operator':proof['display_projection']['inserted_operator_literal']='>'
 elif mutation=='target_unit':proof['display_projection']['same_unit_literal']='g'
 elif mutation=='source_span_bool':proof['source_span'][0]=True
 elif mutation=='source_identity':proof['source_sha256']='0'*64
 elif mutation=='outer_no_guarantee':proof['no_general_or_worst_case_guarantee']=False
 elif mutation=='new_semantic':proof['semantic_approval']=True
 row['verified_source_claim']=deepcopy(proof)
 for e in row['evidence']+row['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(proof)
 if mutation=='all_removed':
  row.pop('verified_source_claim')
  for e in row['evidence']+row['offered_components']:e.pop('verified_source_claim',None)
 elif mutation=='missing_top':row.pop('verified_source_claim')
 elif mutation in {'only_old_top','public_only_with_old_proof'}:
  row['verified_source_claim']=proof['base_source_claim']
  if mutation=='public_only_with_old_proof':
   for e in row['evidence']+row['offered_components']:
    if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(proof['base_source_claim'])
 elif mutation=='component_quote':row['offered_components'][0]['text']='changed source'
 elif mutation=='source_bytes':freeze_case['supplier'].write_bytes(freeze_case['supplier'].read_bytes()+b' changed')
 with pytest.raises(ValueError):freeze(freeze_case,row)


@pytest.mark.parametrize('n',[0,1])
def test_official_whitespace_does_not_reformat_the_replayed_source_derived_outer_body(freeze_case,n):
 body=FRAMES[n];value='30段'if n==0 else'99.9%'
 req=body.replace(value,'≥'+value).replace('30段','30 段').replace('R角','R 角').replace('304抑菌','304 抑菌')
 param=rewrite_case(freeze_case,req,'投标型号：MODEL-A\n5、'+body+'\n6、其他参数：明确')
 row=freeze_case['judgement'];expected=body.replace(value,'≥'+value)
 assert row['offered_text']==expected and row['offered_text']!=req
 assert row['verified_source_claim']['base_source_claim']['claimed_body']==body
 actual=freeze(freeze_case)['clauses'][0]['effective']
 assert actual['offered_text']==expected and actual['offered_source_text']==body

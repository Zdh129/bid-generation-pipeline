"""Independent real-freeze tests for display wrappers and unchanged old facts."""
from pathlib import Path
from copy import deepcopy
import sys,pytest
R=Path(__file__).resolve().parents[1];B=R.parent
sys.path[:0]=[str(R/'tests'),str(R/'tools')]
from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze,save
from test_feature_binding_independent_round11 import rewrite_case
from judge_deviations import judge_one,load_corpus
from bound_supported_display import original_supported_property_result,replay_bound_supported_display

XR='重现性：色度（x，y）+/-0.0004（去离子水）';OR='抗过载保护，可保护称重传感器，防止过载。';SR='耐腐蚀外壳，防止刺激性化学物质对传感器的影响。'
SHELL='全金属外壳，防止刺激性化学物质对传感器的影响，耐腐蚀';CLEAN='可以不借助工具轻松拆卸天平所有玻璃风罩，便于清洁天平；'
RAW=['重现性\n色度(x,y)\n+/-0.0004(去离子水),△E 0.4\n测量时间\n少于30秒',
 '22、抗过载保护，可保护称重传感器，防止过载和秤盘意外掉落。\n23、'+SHELL+'\n24、'+CLEAN,
 '23、'+SHELL+'\n24、'+CLEAN]
REQS=[XR,OR,SR]

def setup(case,n=0):
 parameter=rewrite_case(case,REQS[n],'型号：C-PROPERTY\n技术参数：\n'+RAW[n]);pages=load_corpus(case['work']/'att_corpus')[91]
 return parameter,pages,case['judgement']

@pytest.mark.parametrize('n',[0,1,2])
def test_changed_public_display_preserves_original_local_decision_citations_and_inner_claim(freeze_case,n):
 parameter,pages,j=setup(freeze_case,n);old=original_supported_property_result(parameter,pages);p=j['verified_source_claim']
 assert p['protocol']=='bound_supported_display_projection_v1'and p['semantic_approval']is False
 assert j['verdict']==old['verdict']=='无偏离'and p['base_semantic_result']==old
 assert p['base_source_claim']==old.get('verified_source_claim')
 assert p['base_public_body']==old['offered_text']and p['base_raw_body']==old['offered_source_text']==j['offered_source_text']
 assert len(j['evidence'])==len(old['evidence'])and len(j['offered_components'])==len(old['offered_components'])
 for left,right in zip(j['evidence'],old['evidence']):
  assert all(left[k]==v for k,v in right.items()if k not in {'verified_source_claim','source_span','source_span_basis'})
 assert replay_bound_supported_display(parameter,pages,p,j['offered_text'])
 actual=freeze(freeze_case)['clauses'][0]['effective']
 assert actual['offered_text']==j['offered_text']and actual['offered_source_text']==old['offered_source_text']
 if n==0:assert '去离子水'in actual['offered_text']and '△E 0.4'in p['projection_proof']['raw_quote']
 elif n==1:assert '秤盘意外掉落'in p['projection_proof']['raw_quote']and'秤盘'not in actual['offered_text']
 else:assert all(term in actual['offered_text']for term in ['全金属','耐腐蚀','刺激性化学物质','传感器'])and p['base_source_claim']['protocol']=='named_source_property_v1'
 # Existing unprojected old response is also a truthful valid output.
 assert freeze(freeze_case,old)['clauses'][0]['effective']['offered_text']==old['offered_text']

@pytest.mark.parametrize('change',['base_old_value','base_body','base_evidence','base_inner','graph_xy','water','source_extra','new_body',
 'evidence_identity','missing_top','remove_all','component_quote','base_bool','req_binding','source_bytes'])
def test_actual_freeze_rejects_allmounted_forged_old_decision_or_projection_graph(freeze_case,change):
 parameter,pages,j=setup(freeze_case);j=deepcopy(j);p=deepcopy(j['verified_source_claim'])
 if change=='base_old_value':p['base_semantic_result']['offered_text']=p['base_semantic_result']['offered_text'].replace('0.0004','0.0003')
 elif change=='base_body':p['base_public_body']='fake original'
 elif change=='base_evidence':p['base_semantic_result']['evidence'][0]['page']=2
 elif change=='base_inner':p['base_source_claim']={'approved':True,'protocol':'provider'}
 elif change=='graph_xy':p['projection_proof']['property_graph']['value_literal']='0.4'
 elif change=='water':p['projection_proof']['property_graph']['sample_condition']='蒸馏水'
 elif change=='source_extra':p['projection_proof']['source_extra']['value_literal']='0.0004'
 elif change=='new_body':p['claimed_body']=p['claimed_body'].replace('（去离子水）','');j['offered_text']=p['claimed_body']
 elif change=='base_bool':p['projection_proof']['property_graph']['sample_condition_retained_in_public']=1
 elif change=='req_binding':p['requirement_key']=p['requirement_key'].replace('0.0004','0.0003')
 j['verified_source_claim']=deepcopy(p)
 for e in j['evidence']+j['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if change=='evidence_identity':j['evidence'][0]['source_sha256']='e'*64
 elif change=='missing_top':j.pop('verified_source_claim')
 elif change=='remove_all':
  j.pop('verified_source_claim')
  for e in j['evidence']+j['offered_components']:e.pop('verified_source_claim',None)
 elif change=='component_quote':j['offered_components'][0]['text']='source text deleted'
 elif change=='source_bytes':freeze_case['supplier'].write_bytes(freeze_case['supplier'].read_bytes()+b'changed')
 j['source_claim_replay']={'approved':True,'protocol':'API'}
 with pytest.raises(ValueError):freeze(freeze_case,j)


def test_new_public_shell_with_only_the_old_top_claim_is_rejected(freeze_case):
 parameter,pages,j=setup(freeze_case,2);j=deepcopy(j);old=j['verified_source_claim']['base_source_claim'];j['verified_source_claim']=deepcopy(old)
 for e in j['evidence']+j['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(old)
 with pytest.raises(ValueError):freeze(freeze_case,j)


def test_removed_display_proof_cannot_hide_wrong_numeric_value_or_missing_water(freeze_case):
 parameter,pages,j=setup(freeze_case);j=deepcopy(j);j.pop('verified_source_claim')
 for e in j['evidence']+j['offered_components']:e.pop('verified_source_claim',None)
 j['offered_text']=XR.replace('0.0004','0.0003').replace('（去离子水）','')
 with pytest.raises(ValueError):freeze(freeze_case,j)

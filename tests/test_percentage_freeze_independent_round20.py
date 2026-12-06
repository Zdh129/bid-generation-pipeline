"""Independent percent default-judge and actual freeze boundary checks."""
from pathlib import Path
from copy import deepcopy
import sys,hashlib
import pytest
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tests'),str(R/'tools'),str(R/'.deps')]
from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze
from test_feature_binding_independent_round11 import rewrite_case
BODY='摇床内胆为圆弧角（R角）304抑菌不锈钢，抑菌效果99.9%，拥有抑菌检测；底部可全方位防水冲洗。'
REQ=BODY.replace('效果99.9%','效果≥99.9%');NEXT='配备中空钢化玻璃窗，玻璃窗和门可加热。'
def raw(body=BODY,next=NEXT,tail=''):
 return '投标型号：MODEL-A\n6、'+body+'\n7、'+next+'\n8、显示方式：LCD触摸屏'+tail

def test_default_judge_real_freeze_full_source_point_and_entire_AND(freeze_case):
 c=freeze_case;param=rewrite_case(c,REQ,raw());j=c['judgement'];assert j['offered_text']==REQ and j['offered_source_text']==BODY
 outer=j['verified_source_claim'];assert outer['protocol']=='bound_complete_frame_display_v1'
 proof=outer['base_source_claim'];assert proof['protocol']=='complete_statement_same_literal_scalar_v1'
 assert proof['semantic_graph']['scalar_binding']['role']=='explicit_named_percentage_property'
 assert proof['claimed_body']==proof['raw_quote']==BODY and '≥'not in proof['claimed_body']
 assert outer['base_semantic_result']['verified_source_claim']==proof and outer['base_semantic_result']['offered_text']==BODY
 assert outer['semantic_approval']is False and outer['no_general_or_worst_case_guarantee']is True
 from judge_deviations import judge_one,load_corpus
 original=judge_one(param,load_corpus(c['work']/'att_corpus')[91],[],allow_complete_bound_display=False)
 assert original['offered_text']==BODY and original['offered_source_text']==BODY and original['verified_source_claim']==proof
 f=freeze(c)['clauses'][0]['effective'];assert f['offered_text']==REQ and f['offered_source_text']==BODY
 assert f['source_claim_replay']['body_sha256']==hashlib.sha256(REQ.encode()).hexdigest()
 assert f['verified_source_claim']['base_source_claim']['semantic_graph']['all_original_numeric_literals']==['304','99.9']
 for name in ['evidence','offered_components']:
  assert len(j[name])==len(outer['base_semantic_result'][name])

@pytest.mark.parametrize('change',['all_removed','missing_top','public_bound','fullmount_value','fullmount_material','fullmount_closing','scope_flag'])
def test_provider_allmounted_proof_cannot_change_actual_percentage_or_scope(freeze_case,change):
 c=freeze_case;rewrite_case(c,REQ,raw());j=deepcopy(c['judgement']);p=deepcopy(j['verified_source_claim']);inner=p['base_source_claim']
 if change=='public_bound':inner['claimed_body']=REQ;j['offered_text']=REQ
 elif change=='fullmount_value':inner['semantic_graph']['source_value_literal']='100'
 elif change=='fullmount_material':inner['parts'][0]['raw_text']=inner['parts'][0]['raw_text'].replace('304','316')
 elif change=='fullmount_closing':inner['following_boundary']['independent_closing_grammar']['grammar']['complete_original_text']='具有相应功能'
 elif change=='scope_flag':p['approved']=True
 j['verified_source_claim']=deepcopy(p)
 for e in j['evidence']+j['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if change in {'all_removed','missing_top'}:j.pop('verified_source_claim')
 if change=='all_removed':
  for e in j['evidence']+j['offered_components']:e.pop('verified_source_claim',None)
 with pytest.raises(ValueError):freeze(c,j)

@pytest.mark.parametrize('closing',['配备该保护装置','采用其配套附件','配备这些附件','具有相应功能',
 '配备支持该功能的附件','配备中空钢化玻璃窗，具有支持该功能的装置'])
def test_unresolved_source_reference_remains_pending_at_final_judge_and_freeze(freeze_case,closing):
 c=freeze_case;rewrite_case(c,REQ,raw(next=closing),expected_verdict='无证据待确认')
 assert not c['judgement'].get('verified_source_claim')
 assert freeze(c)['clauses'][0]['effective']['verdict']=='无证据待确认'

@pytest.mark.parametrize('tail',['\n本节功能全部选配','\n以上参数所有均为示例','\n前述参数各项仅供参考'])
def test_common_postnoun_scope_is_not_bypassed_by_percentage_or_legacy(freeze_case,tail):
 c=freeze_case;rewrite_case(c,REQ,raw(tail=tail),expected_verdict='无证据待确认')
 assert freeze(c)['clauses'][0]['effective']['verdict']=='无证据待确认'

def test_missing_manufacturer_testing_assertion_cannot_be_borrowed(freeze_case):
 c=freeze_case;rewrite_case(c,REQ,raw(body=BODY.replace('拥有抑菌检测；','')),expected_verdict='无证据待确认')
 assert freeze(c)['clauses'][0]['effective']['verdict']=='无证据待确认'

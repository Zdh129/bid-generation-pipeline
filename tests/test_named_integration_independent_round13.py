"""Independent named-property fallback, exact trigger masking and real freeze."""
from copy import deepcopy
import json

import pytest

from test_named_properties_independent_round13 import pages,native,CASES,LEVEL
from test_feature_binding_independent_round11 import rewrite_case
from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze
from judge_deviations import judge_one


def parameter(req):
    return {'id':'independent-named','device_seq':91,'device':'仪器','param_n':1,'star':False,'text':req,'needs_review':False}


@pytest.mark.parametrize('req,source',CASES)
def test_final_judge_recovers_closed_named_request_and_keeps_raw_properties(pages,req,source):
    corpus=pages([native(source)])
    row=judge_one(parameter(req),corpus,[])
    assert row['verdict']=='无偏离'
    assert row['verified_source_claim']['protocol']=='named_source_property_v1'
    assert row['offered_source_text']==source
    if req in {'单模块传感器','水平控制系统'}:assert row['offered_text']==req


@pytest.mark.parametrize('parent',['未提供：','以下均不具备：','本页仅供参考：','可选配置：','招标参数：','要求值：'])
def test_typed_activation_mask_does_not_hide_parent_absence_or_required_role(pages,parent):
    corpus=pages([parent+'\n技术参数：\n'+native(LEVEL)])
    row=judge_one(parameter('水平控制系统'),corpus,[])
    assert row['verdict']not in {'无偏离','正偏离'}


def test_plain_json_condition_or_named_flags_cannot_mask_real_absence(pages):
    raw=native('未提供水平控制系统。当仪器不处于水平状态时，仅供演示。')
    corpus=pages([raw]);fake={'protocol':'named_source_property_v1','claimed_body':'水平控制系统',
        'approved':True,'all_source_conditions_retained':['未提供水平控制系统'],
        'condition_semantics':[{'type':'activation_trigger','does_not_limit_named_system_existence':True}]}
    for marker in ['verified_source_claim','_verified_named_property_receipt']:
        page=dict(corpus[0],**{marker:fake})
        assert judge_one(parameter('水平控制系统'),[page],[])['verdict']not in {'无偏离','正偏离'}


def test_second_page_does_not_clear_first_page_optional_scope_at_final_judge(pages):
    corpus=pages(['设备型号：LOCAL-MODEL\n1、正常参数：明确\n2、以下均不提供：',
        '3、'+LEVEL+'\n4、其他参数：明确'])
    assert judge_one(parameter('水平控制系统'),corpus,[])['verdict']not in {'无偏离','正偏离'}


@pytest.mark.parametrize('req,source',CASES)
def test_real_freeze_locally_replays_named_claim_and_focused_body(freeze_case,req,source):
    rewrite_case(freeze_case,req,native(source))
    row=deepcopy(freeze_case['judgement']);row['source_claim_replay']={'approved':True,'provider':'API'}
    effective=freeze(freeze_case,row)['clauses'][0]['effective']
    assert effective['verified_source_claim']['protocol']=='named_source_property_v1'
    assert effective['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
    assert effective['offered_source_text']==source
    if req in {'单模块传感器','水平控制系统'}:assert effective['offered_text']==req


@pytest.mark.parametrize('change',['raw_condition','condition_semantics','condition_span','parent',
                                  'model_ancestor','public_type','body'])
def test_freeze_rejects_condition_graph_edits_even_if_all_mounted_proofs_agree(freeze_case,change):
    rewrite_case(freeze_case,'水平控制系统',native(LEVEL))
    row=deepcopy(freeze_case['judgement']);proof=deepcopy(row['verified_source_claim'])
    if change=='raw_condition':proof['all_source_conditions_retained']=[]
    elif change=='condition_semantics':proof['condition_semantics']=[]
    elif change=='condition_span':proof['condition_source_spans'][0]['span'][0]+=1
    elif change=='parent':proof['parent_context']['text']='未提供：'
    elif change=='model_ancestor':proof['source_model_context']['source_model_declaration']['raw_quote']='设备型号：OTHER-MODEL'
    elif change=='public_type':proof['public_projection_type']='provider_approved'
    else:row['offered_text']='水平控制系统，自动调平'
    row['verified_source_claim']=deepcopy(proof)
    for e in row['evidence']+row['offered_components']:
        if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(proof)
    row['source_claim_replay']={'approved':True}
    with pytest.raises(ValueError):freeze(freeze_case,row)


def test_freeze_cannot_discard_ancillary_numeric_properties_from_exists_proof(freeze_case):
    req,source=CASES[0];rewrite_case(freeze_case,req,native(source))
    row=deepcopy(freeze_case['judgement']);proof=deepcopy(row['verified_source_claim'])
    assert row['offered_text']=='单模块传感器'
    proof['property_graph'].pop('actual_parameters')
    row['verified_source_claim']=deepcopy(proof)
    for e in row['evidence']+row['offered_components']:
        if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(proof)
    with pytest.raises(ValueError):freeze(freeze_case,row)

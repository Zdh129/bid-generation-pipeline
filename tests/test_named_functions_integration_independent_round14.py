"""Independent final-judge and actual freeze checks for four closed functions."""
from copy import deepcopy
import pytest

from test_named_properties_independent_round13 import pages,native,LEVEL
from test_named_functions_independent_round14 import CASES,CURVE,CHART
from test_named_integration_independent_round13 import parameter
from test_feature_binding_independent_round11 import rewrite_case
from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze
from judge_deviations import judge_one


@pytest.mark.parametrize('req,source',CASES)
def test_final_judge_uses_complete_actual_function_and_all_original_values(pages,req,source):
    corpus=pages([native(source)]);row=judge_one(parameter(req),corpus,[])
    assert row['verdict']=='无偏离'
    assert row['verified_source_claim']['protocol']=='named_source_property_v1'
    assert row['offered_source_text']==source
    expected=source if (req,source)==CASES[2]else req
    assert row['offered_text'].rstrip('；;。')==expected.rstrip('；;。')
    if expected==req:
        typed=row['verified_source_claim']['typed_projection']
        assert typed['source_graph']==row['verified_source_claim']['property_graph']
        assert typed['source_body_before_projection']==source.rstrip('。；;')
        assert typed['complete_requested_atoms_AND_verified']is True


@pytest.mark.parametrize('req,source',CASES[:2])
def test_final_judge_accepts_prior_closed_level_activation_but_keeps_its_raw_scope(pages,req,source):
    raw='设备型号：LOCAL-MODEL\n1、'+LEVEL+'\n2、具有方法向导\n3、'+source+'\n4、其他参数'
    corpus=pages([raw]);row=judge_one(parameter(req),corpus,[])
    assert row['verdict']=='无偏离'
    proof=row['verified_source_claim'];assert proof['parent_context']['text'].startswith('设备型号：LOCAL-MODEL\n1、'+LEVEL)
    assert len(proof['parent_scope_disambiguations'])==1


@pytest.mark.parametrize('parent',['典型数据：','以下均为典型数据：','样品条件：指定粉末',
    '测试条件：实验室条件','以下均不提供：','可选功能：','招标参数：'])
def test_final_judge_cannot_mask_real_parent_constraints_with_the_level_trigger(pages,parent):
    raw='设备型号：LOCAL-MODEL\n1、'+LEVEL+'\n2、'+parent+'\n技术参数：\n3、'+CURVE+'\n4、其他参数'
    corpus=pages([raw]);row=judge_one(parameter(CASES[0][0]),corpus,[])
    assert row['verdict']not in {'无偏离','正偏离'}


@pytest.mark.parametrize('req,source',CASES)
def test_actual_freeze_reconstructs_function_raw_source_and_public_body(freeze_case,req,source):
    rewrite_case(freeze_case,req,native(source))
    row=deepcopy(freeze_case['judgement']);row['source_claim_replay']={'approved':True}
    effective=freeze(freeze_case,row)['clauses'][0]['effective']
    assert effective['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
    assert effective['verified_source_claim']['protocol']=='named_source_property_v1'
    assert effective['offered_source_text']==source
    expected=source if (req,source)==CASES[2]else req
    assert effective['offered_text'].rstrip('；;。')==expected.rstrip('；;。')
    if expected==req:
        typed=effective['verified_source_claim']['typed_projection']
        assert typed['source_graph']==effective['verified_source_claim']['property_graph']
        assert typed['source_body_before_projection']==source.rstrip('。；;')
        assert typed['complete_requested_atoms_AND_verified']is True


@pytest.mark.parametrize('change',['mask_span','mask_quote','parent','body','graph'])
def test_freeze_rejects_all_mount_forgery_of_parent_masks_time_or_function_graph(freeze_case,change):
    req,source=CASES[0]
    raw='设备型号：LOCAL-MODEL\n1、'+LEVEL+'\n2、具有方法向导\n3、'+source+'\n4、其他参数'
    rewrite_case(freeze_case,req,raw)
    row=deepcopy(freeze_case['judgement']);proof=deepcopy(row['verified_source_claim'])
    if change=='mask_span':proof['parent_scope_disambiguations'][0]['activation_source_span']=[0,7]
    elif change=='mask_quote':proof['parent_scope_disambiguations'][0]['activation_raw_quote']='以下均不提供'
    elif change=='parent':proof['parent_context']['text']='可选配置：'
    elif change=='body':row['offered_text']='实时测定曲线：自动分析全部结果'
    else:proof['property_graph']['target']='最终结果'
    row['verified_source_claim']=deepcopy(proof)
    for record in row['evidence']+row['offered_components']:
        if record.get('verified_source_claim'):record['verified_source_claim']=deepcopy(proof)
    with pytest.raises(ValueError):freeze(freeze_case,row)

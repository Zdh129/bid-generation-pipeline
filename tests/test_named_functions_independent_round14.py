"""Independent complete-function objects, exact source values and prior scope."""
from copy import deepcopy
import pytest

from test_named_properties_independent_round13 import named,pages,native,LEVEL

CURVE='实时测定曲线：通过实时的图形化界面显示测量过程；'
CHART='控制图表：显示样品水分含量的变化趋势。'
PREDICT='内置快速预测功能，可在2-3分钟内快速预测出样品的最终水份结果'
LANGUAGE='具有多种语言选择，其中包括了中文'
CASES=[('实时测定曲线：可图形化显示测量过程；',CURVE),
       ('控制图表：可显示样品水分含量的变化趋势；',CHART),
       ('具有快速预测最终水分结果的功能；',PREDICT),
       ('具有多种语言选择，包括中文',LANGUAGE)]


@pytest.mark.parametrize('req,source',CASES)
def test_complete_function_body_keeps_actual_source_object_predicates_values_and_raw(pages,req,source):
    corpus=pages([native(source)])
    candidate=named.named_property_candidates(req,corpus[0],all_pages=corpus)[0]
    proof=named.named_property_receipt(candidate)
    assert proof['raw_quote']==source
    if source==PREDICT:
        assert candidate['text']==source.rstrip('。；;')and 'typed_projection'not in proof
    else:
        assert candidate['text']==req
        typed=proof['typed_projection']
        assert typed['source_body_before_projection']==source.rstrip('。；;')
        assert typed['source_graph']==proof['property_graph']
        assert typed['complete_requested_atoms_AND_verified']is True
        assert typed['raw_words_and_all_source_properties_preserved']is True
    assert corpus[0]['text'][slice(*proof['source_span'])]==source
    assert named.replay_named_property(req,corpus,proof,candidate['text'])
    for atom in proof['requested_atom_AND_links']:
        assert corpus[0]['text'][slice(*atom['span'])]==atom['raw_quote']
    if source==PREDICT:
        assert '2-3分钟'in candidate['text']and'样品的最终水份结果'in candidate['text']
        assert proof['property_graph']['actual_prediction_time_minutes']=={'low':'2','high':'3','source_separator':'-'}
        assert proof['property_graph']['orthographic_binding']=={'source':'水份','request':'水分',
            'domain':'final_sample_water_content','exact_complete_frame_only':True}
    if source==LANGUAGE:
        assert proof['property_graph']['explicit_included_member']=='中文'
        assert proof['property_graph']['no_other_language_or_count_inference']is True


@pytest.mark.parametrize('source',[CURVE,CHART])
def test_complete_closed_prior_level_trigger_is_not_a_denial_of_later_functions(pages,source):
    req=CASES[0][0]if source==CURVE else CASES[1][0]
    text='设备型号：LOCAL-MODEL\n1、'+LEVEL+'\n2、具有方法向导\n3、'+source+'\n4、其他参数：明确'
    corpus=pages([text]);candidate=named.named_property_candidates(req,corpus[0],all_pages=corpus)[0]
    proof=named.named_property_receipt(candidate);disambiguations=proof['parent_scope_disambiguations']
    assert len(disambiguations)==1
    item=disambiguations[0]
    assert item['raw_quote']==LEVEL
    assert item['activation_raw_quote']=='当仪器不处于水平状态时'
    assert text[slice(*item['activation_source_span'])]==item['activation_raw_quote']
    assert text[slice(*item['source_span'])]==LEVEL
    assert item['following_boundary']['text']=='2、具有方法向导'
    assert item['does_not_reset_parent_scope']is True
    assert proof['parent_context']['text']==text[:proof['complete_declaration_span'][0]]
    changed=deepcopy(proof);changed['parent_scope_disambiguations'][0]['activation_source_span']=[0,7]
    assert not named.replay_named_property(req,corpus,changed,candidate['text'])


@pytest.mark.parametrize('parent',['以下功能为选配：','以下均不具备：','未提供：','仅供参考：',
    '招标参数：','要求值：','典型功能：','典型数据：','以下均为典型数据：',
    '样品条件：特定粉末','测试条件：实验室条件','仅当样品干燥时：'])
def test_prior_positive_trigger_does_not_reset_independent_restrictive_parent_scope(pages,parent):
    req=CASES[0][0]
    text='设备型号：LOCAL-MODEL\n1、'+LEVEL+'\n2、'+parent+'\n技术参数：\n3、'+CURVE+'\n4、其他参数'
    corpus=pages([text])
    assert not named.named_property_candidates(req,corpus[0],all_pages=corpus)


@pytest.mark.parametrize('prior',[LEVEL.replace('及时提醒操作人员，',''),
    LEVEL.replace('水平控制系统：','未提供水平控制系统：'),
    LEVEL+'\n以下均不支持：',LEVEL+'，以下功能未配备'])
def test_incomplete_level_or_additional_denial_cannot_be_disambiguated_away(pages,prior):
    corpus=pages(['设备型号：LOCAL-MODEL\n1、'+prior+'\n2、具有方法向导\n3、'+CURVE+'\n4、其他参数'])
    assert not named.named_property_candidates(CASES[0][0],corpus[0],all_pages=corpus)


@pytest.mark.parametrize('req,source',[
    (CASES[0][0],CURVE.replace('测量过程','最终结果')),
    (CASES[0][0],CURVE.replace('实时的图形化界面','触摸屏界面')),
    (CASES[0][0],'具有触摸屏，可记录测量数据'),
    (CASES[1][0],CHART.replace('水分含量','温度')),
    (CASES[1][0],CHART.replace('变化趋势','测量数值')),
    (CASES[2][0],PREDICT.replace('最终','中间')),
    (CASES[2][0],PREDICT+'，仅用于指定样品'),
    (CASES[2][0],PREDICT.replace('样品的最终水份','样品的最终质量')),
    (CASES[3][0],'界面显示中文'),
    (CASES[3][0],LANGUAGE.replace('中文','英文')),
    (CASES[3][0],LANGUAGE+'（选配）'),
])
def test_missing_objects_predicates_finality_or_added_limits_do_not_match(pages,req,source):
    corpus=pages([native(source)])
    assert not named.named_property_candidates(req,corpus[0],all_pages=corpus)


@pytest.mark.parametrize('req,source',CASES)
def test_ordinary_json_and_other_same_device_declarations_cannot_self_approve(pages,req,source):
    corpus=pages([native(source)]);opposite=pages([native('未提供'+source)])
    assert not named.named_property_candidates(req,corpus[0],all_pages=corpus+opposite)
    forged=dict(corpus[0],_local_source_page_receipt=str(corpus[0]['_local_source_page_receipt']),approved=True)
    assert not named.named_property_candidates(req,forged,all_pages=[forged])
    candidate=named.named_property_candidates(req,corpus[0],all_pages=corpus)[0]
    proof=named.named_property_receipt(candidate)
    altered=deepcopy(proof);altered['property_graph']['object']='另一个对象'
    assert not named.replay_named_property(req,corpus,altered,candidate['text'])
    assert named.named_property_receipt(dict(candidate,text=candidate['text']+'，额外功能'))is None


def test_water_word_correspondence_keeps_actual_time_and_does_not_become_general_synonym(pages):
    for spelling in ['水份','水分']:
        source=PREDICT.replace('水份',spelling);corpus=pages([native(source)])
        candidate=named.named_property_candidates(CASES[2][0],corpus[0],all_pages=corpus)[0]
        assert candidate['text']==source
        proof=named.named_property_receipt(candidate)
        assert not named.replay_named_property(CASES[2][0],corpus,proof,source.replace('2-3分钟','≤2分钟'))
    corpus=pages([native(PREDICT)])
    assert not named.named_property_candidates('具有快速预测最终干物质结果的功能',corpus[0],all_pages=corpus)


def test_prior_model_page_parent_limits_are_not_reset_by_functions_on_the_next_page(pages):
    for parent in ['以下均为选配：','以下均不提供：','招标参数：','典型数据：','以下均为典型数据：','样品条件：特定粉末']:
        corpus=pages(['设备型号：LOCAL-MODEL\n1、正常参数\n2、'+parent,
            '3、'+LEVEL+'\n4、具有方法向导\n5、'+CURVE+'\n6、其他参数'])
        assert not named.named_property_candidates(CASES[0][0],corpus[1],all_pages=corpus)

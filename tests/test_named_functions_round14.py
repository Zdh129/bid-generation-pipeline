from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys
import pytest

BASE=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(BASE/'repo_candidate/tools'))
from source_claims import attest_source_page
from named_properties import named_property_candidates,named_property_receipt,replay_named_property
SOURCE_LEVEL='水平控制系统：当仪器不处于水平状态时，及时提醒操作人员，确保准确的测定结果；'

@pytest.fixture
def local(tmp_path):
    import hashlib
    import pymupdf
    source=tmp_path/'manufacturer.pdf'
    with pymupdf.open() as pdf:
        pdf.new_page();pdf.save(source)
    def page(body,prefix=''):
        return attest_source_page({'file':source.name,'source_file':source.name,'source_path':str(source),
            'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'kind':'confirm','page':1,
            'device_seq':1,'verification_status':'auto_passed','needs_review':False,
            'text':prefix+'设备型号：MODEL-A\n1、'+body+'\n2、其他参数：0\n'})
    return page

CURVE_REQ='实时测定曲线：可图形化显示测量过程；'
CURVE='实时测定曲线：通过实时的图形化界面显示测量过程；'
CHART_REQ='控制图表：可显示样品水分含量的变化趋势；'
CHART='控制图表：显示样品水分含量的变化趋势。'
PREDICT_REQ='具有快速预测最终水分结果的功能；'
PREDICT='内置快速预测功能，可在2-3分钟内快速预测出样品的最终水份结果'
LANG_REQ='具有多种语言选择，包括中文'
LANG='具有多种语言选择，其中包括了中文'


@pytest.mark.parametrize('req,body',[(CURVE_REQ,CURVE),(CHART_REQ,CHART),
                                    (PREDICT_REQ,PREDICT),(LANG_REQ,LANG)])
def test_four_complete_positive_graphs_keep_source_words_values_and_replay(local,req,body):
    page=local(body);claims=named_property_candidates(req,page);assert len(claims)==1
    candidate=claims[0];proof=named_property_receipt(candidate);assert proof
    assert proof['raw_quote']==body
    if req==PREDICT_REQ:
        assert candidate['text']==body.rstrip('。；;')and 'typed_projection'not in proof
    else:
        assert candidate['text']==req
        typed=proof['typed_projection']
        assert typed['source_body_before_projection']==body.rstrip('。；;')
        assert typed['source_graph']==proof['property_graph']
        assert typed['complete_requested_atoms_AND_verified']is True
        assert typed['raw_words_and_all_source_properties_preserved']is True
    assert replay_named_property(req,[page],proof,candidate['text'])
    for atom in proof['requested_atom_AND_links']:
        a,b=atom['span'];assert page['text'][a:b]==atom['raw_quote']
    if req==PREDICT_REQ:
        assert '2-3分钟' in candidate['text'] and '样品' in candidate['text']
        assert '最终水份结果' in candidate['text']
        assert proof['property_graph']['actual_prediction_time_minutes']=={
            'low':'2','high':'3','source_separator':'-'}
        assert proof['property_graph']['orthographic_binding']['domain']=='final_sample_water_content'


@pytest.mark.parametrize('req,body',[
    (CURVE_REQ,CURVE.replace('实时的图形化界面','显示屏')),
    (CURVE_REQ,CURVE.replace('显示测量过程','显示测量终值')),
    (CURVE_REQ,'实时测定曲线'),
    (CURVE_REQ,CURVE+'仅当样品为2g时才可用'),
    (CHART_REQ,CHART.replace('样品水分含量','环境湿度')),
    (CHART_REQ,CHART.replace('变化趋势','数值')),
    (CHART_REQ,'控制图表'),
    (PREDICT_REQ,PREDICT.replace('内置快速预测功能','内置预测功能')),
    (PREDICT_REQ,PREDICT.replace('最终水份结果','中间水份结果')),
    (PREDICT_REQ,PREDICT.replace('水份','水温')),
    (PREDICT_REQ,PREDICT.replace('水份','蛋白质')),
    (PREDICT_REQ,PREDICT.replace('分钟','秒')),
    (PREDICT_REQ,PREDICT+'（典型结果）'),
    (PREDICT_REQ,PREDICT+'（仅适用标准样品）'),
    (LANG_REQ,'本说明书采用中文编写'),
    (LANG_REQ,'具有中文显示'),
    (LANG_REQ,'具有多种语言选择'),
    (LANG_REQ,LANG.replace('中文','英文')),
    (LANG_REQ,LANG+'，需选配语言包'),
])
def test_missing_atoms_wrong_objects_words_and_constraints_refuse(local,req,body):
    assert not named_property_candidates(req,local(body))


@pytest.mark.parametrize('prefix',['典型功能：\n','以下为典型参数：\n','样品条件：标准样品\n',
    '仅当样品为A时才支持：\n','可选功能：\n','以下不提供：\n','招标参数：\n',
    '要求值：\n','当样品为标准物质时：\n'])
def test_independent_true_parent_limits_not_erased_by_previous_activation(local,prefix):
    page=local(CURVE)
    raw=prefix+'设备型号：MODEL-A\n1、'+SOURCE_LEVEL+'\n2、'+CURVE+'\n3、其他参数：0'
    page=attest_source_page({**page,'text':raw})
    assert not named_property_candidates(CURVE_REQ,page)


def test_only_precise_closed_previous_activation_is_screened_and_raw_stays(local):
    page=local(CURVE)
    raw='设备型号：MODEL-A\n1、'+SOURCE_LEVEL+'\n2、'+CURVE+'\n3、其他参数：0'
    page=attest_source_page({**page,'text':raw})
    candidate=named_property_candidates(CURVE_REQ,page)[0]
    proof=named_property_receipt(candidate)
    dis=proof['parent_scope_disambiguations'];assert len(dis)==1
    item=dis[0];a,b=item['activation_source_span']
    assert raw[a:b]==item['activation_raw_quote']=='当仪器不处于水平状态时'
    assert item['following_boundary']['text'].startswith('2、实时测定曲线')
    assert SOURCE_LEVEL in proof['parent_context']['text']
    assert replay_named_property(CURVE_REQ,[page],proof,candidate['text'])
    for bad_prior in [SOURCE_LEVEL.replace('及时提醒操作人员','不提醒操作人员'),
                      SOURCE_LEVEL+'\n仅当样品为A时支持后续功能']:
        bad=attest_source_page({**page,'text':raw.replace(SOURCE_LEVEL,bad_prior)})
        assert not named_property_candidates(CURVE_REQ,bad)
    altered=deepcopy(proof);altered['parent_scope_disambiguations'][0]['activation_source_span'][0]+=1
    assert not replay_named_property(CURVE_REQ,[page],altered,candidate['text'])


def test_actual_time_values_preserved_and_water_spelling_is_domain_limited(local):
    page=local(PREDICT.replace('2-3','4-5'))
    candidate=named_property_candidates(PREDICT_REQ,page)[0]
    assert '4-5分钟' in candidate['text'] and '2-3' not in candidate['text']
    proof=named_property_receipt(candidate)
    assert not replay_named_property(PREDICT_REQ,[page],proof,candidate['text'].replace('4-5','2-3'))
    standard=local(PREDICT.replace('水份','水分'))
    assert named_property_candidates(PREDICT_REQ,standard)
    assert not named_property_candidates('具有快速预测最终蛋白质结果的功能',page)


def test_json_and_scalar_identity_mutations_cannot_replay_new_graph(local):
    page=local(LANG);candidate=named_property_candidates(LANG_REQ,page)[0]
    proof=named_property_receipt(candidate)
    raw={k:v for k,v in page.items() if k!='_local_source_page_receipt'}
    assert not named_property_candidates(LANG_REQ,raw)
    forged={**candidate,'_verified_named_property_receipt':str(candidate['_verified_named_property_receipt'])}
    assert named_property_receipt(forged) is None
    for key,value in [('device_seq',True),('page',1.0),('source_sha256','0'*64),('kind','brochure')]:
        changed={**page,key:value}
        assert not replay_named_property(LANG_REQ,[changed],proof,candidate['text'])


@pytest.mark.parametrize('parent',['典型功能：','样品条件：标准物质','以下均为选配：',
                                  '以下均不提供：','招标参数：','只有当样品为A时才支持：'])
def test_true_limits_on_previous_physical_page_do_not_reset_at_the_break(tmp_path,parent):
    import hashlib
    import pymupdf
    source=tmp_path/'two_pages.pdf'
    with pymupdf.open() as pdf:
        pdf.new_page();pdf.new_page();pdf.save(source)
    base={'file':source.name,'source_file':source.name,'source_path':str(source),
          'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'kind':'confirm',
          'device_seq':1,'verification_status':'auto_passed','needs_review':False}
    first=attest_source_page({**base,'page':1,'text':'设备型号：MODEL-A\n1、正常参数\n2、'+parent})
    second=attest_source_page({**base,'page':2,'text':'3、'+CURVE+'\n4、其他参数：0'})
    assert not named_property_candidates(CURVE_REQ,second,all_pages=[first,second])


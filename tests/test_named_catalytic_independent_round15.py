"""Independent isolated furnace graph tests; no production import replacement."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'tools')]
from test_named_properties_independent_round13 import pages,native

import named_properties as module
REQ='内置催化裂解炉，可在较低温度下有效去除烃类物质，降低功耗和热输出'
SOURCE='内置经优化的催化裂解炉，可在较低温度下有效去除烃类物质，极大地降低了功耗和热输出。'


@pytest.mark.parametrize('source',[REQ+'。',SOURCE])
def test_complete_furnace_graph_keeps_operating_condition_and_both_reductions(pages,source):
    corpus=pages([native(source)]);candidate=module.named_property_candidates(REQ,corpus[0],all_pages=corpus)[0]
    proof=module.named_property_receipt(candidate)
    assert candidate['text']==REQ and proof['raw_quote']==source
    assert proof['property_graph']['removal']=={'predicate':'有效去除','target':'烃类物质','operating_condition':'较低温度下'}
    assert proof['property_graph']['reductions']=={'predicate':'降低','targets':['功耗','热输出']}
    assert proof['all_source_conditions_retained']==['较低温度下']
    assert proof['condition_semantics']==[{'text':'较低温度下','type':'operating_condition','retained_in_public_body':True}]
    assert '较低温度下'in candidate['text']
    assert module.replay_named_property(REQ,corpus,proof,candidate['text'])
    for atom in proof['requested_atom_AND_links']:assert corpus[0]['text'][slice(*atom['span'])]==atom['raw_quote']


@pytest.mark.parametrize('source',[
    SOURCE.replace('内置','外置'),SOURCE.replace('较低温度下','常温下'),SOURCE.replace('较低温度下',''),
    SOURCE.replace('烃类物质','二氧化碳'),SOURCE.replace('有效去除','检测'),
    SOURCE.replace('功耗和热输出','功耗'),SOURCE.replace('功耗和热输出','热输出'),
    SOURCE.replace('功耗和热输出','功耗或热输出'),SOURCE+'仅用于指定气体',
    SOURCE.replace('催化裂解炉','催化裂解炉选配'),SOURCE.replace('降低了功耗','未降低功耗'),
    SOURCE.replace('极大地降低了功耗和热输出','由外部系统降低功耗和热输出'),
])
def test_missing_predicate_wrong_object_or_any_condition_is_not_recovered_by_keywords(pages,source):
    corpus=pages([native(source)])
    assert not module.named_property_candidates(REQ,corpus[0],all_pages=corpus)


@pytest.mark.parametrize('parent',['可选功能：','未提供：','招标参数：','典型数据：','以下均为典型数据：','样品条件：特定气体'])
def test_furnace_function_does_not_escape_a_restrictive_parent(pages,parent):
    corpus=pages([parent+'\n技术参数：\n'+native(SOURCE)])
    assert not module.named_property_candidates(REQ,corpus[0],all_pages=corpus)


def test_operating_condition_cannot_be_removed_or_reclassified_as_an_existence_trigger(pages):
    corpus=pages([native(SOURCE)]);candidate=module.named_property_candidates(REQ,corpus[0],all_pages=corpus)[0]
    proof=module.named_property_receipt(candidate)
    for field in ['condition_semantics','condition_source_spans','all_source_conditions_retained']:
        changed=deepcopy(proof);changed[field]=[]
        assert not module.replay_named_property(REQ,corpus,changed,REQ)
    changed=deepcopy(proof);changed['condition_semantics'][0]['type']='activation_trigger'
    assert not module.replay_named_property(REQ,corpus,changed,REQ)
    assert not module.replay_named_property(REQ,corpus,proof,REQ.replace('较低温度下',''))


def test_same_device_denial_and_plain_json_receipt_cannot_issue_furnace_claim(pages):
    corpus=pages([native(SOURCE)]);opposite=pages([native('未提供催化裂解炉')])
    assert not module.named_property_candidates(REQ,corpus[0],all_pages=corpus+opposite)
    bare=dict(corpus[0],_local_source_page_receipt=str(corpus[0]['_local_source_page_receipt']))
    assert not module.named_property_candidates(REQ,bare,all_pages=[bare])

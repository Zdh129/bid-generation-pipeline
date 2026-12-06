"""Isolated independent AND/floor screen graph and three public projections."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'tools')]
from test_named_properties_independent_round13 import pages,native
from test_named_functions_independent_round14 import CASES
import named_properties as module
REQ='不低于7英寸中文彩色智能触摸屏'


@pytest.mark.parametrize('size',['7','7.0','7.1','10'])
def test_all_five_screen_attributes_and_actual_size_cover_floor_without_rewriting_actual(pages,size):
    source=size+'英寸中文彩色智能触摸屏'
    corpus=pages(['型号：LOCAL-MODEL\n9、普通参数：明确\n10、'+source+'\n11、其他参数：明确'])
    candidate=module.named_property_candidates(REQ,corpus[0],all_pages=corpus)[0];proof=module.named_property_receipt(candidate)
    assert candidate['text']==source and proof['raw_quote']==source
    assert proof['property_graph']['actual_size']=={'value':size,'unit':'英寸'}
    assert proof['property_graph']['no_LCD_OLED_resolution_or_supply_quantity_inferred']is True
    assert len(proof['requested_atom_AND_links'])==5
    assert proof['typed_numeric_entailment']['source_value']==size
    assert proof['typed_numeric_entailment']['requirement_lower_bound']=='7'
    assert module.replay_named_property(REQ,corpus,proof,source)


@pytest.mark.parametrize('source',['6.9英寸中文彩色智能触摸屏','7cm中文彩色智能触摸屏',
    '7英寸彩色智能触摸屏','7英寸中文智能触摸屏','7英寸中文彩色触摸屏','7英寸中文彩色智能显示屏',
    '7英寸中文彩色智能触摸屏（选配）','7英寸中文彩色智能触摸屏，仅用于演示',
    '7英寸中文彩色智能触摸屏，分辨率1920x1080'])
def test_missing_any_attribute_lower_size_unknown_dimension_or_extra_limit_cannot_pass(pages,source):
    corpus=pages([native(source)])
    assert not module.named_property_candidates(REQ,corpus[0],all_pages=corpus)


def test_decimal_text_is_not_reinterpreted_as_ordinal_and_seven_inch_screen(pages):
    corpus=pages(['型号：LOCAL-MODEL\n10.7英寸中文彩色智能触摸屏\n11、其他参数'])
    assert not module.named_property_candidates(REQ,corpus[0],all_pages=corpus)


@pytest.mark.parametrize('parent',['可选配置：','以下均不提供：','招标参数：','典型数据：','样品条件：指定样品'])
def test_screen_attributes_do_not_escape_parent_scope(pages,parent):
    corpus=pages([parent+'\n'+native('7英寸中文彩色智能触摸屏')])
    assert not module.named_property_candidates(REQ,corpus[0],all_pages=corpus)


def test_screen_floor_proof_json_or_lcd_request_cannot_be_forged(pages):
    corpus=pages([native('7英寸中文彩色智能触摸屏')]);candidate=module.named_property_candidates(REQ,corpus[0],all_pages=corpus)[0]
    proof=module.named_property_receipt(candidate)
    altered=deepcopy(proof);altered['typed_numeric_entailment']['source_value']='8'
    assert not module.replay_named_property(REQ,corpus,altered,candidate['text'])
    bare=dict(corpus[0],_local_source_page_receipt=str(corpus[0]['_local_source_page_receipt']))
    assert not module.named_property_candidates(REQ,bare,all_pages=[bare])
    assert not module.named_property_candidates('不低于7英寸中文彩色智能液晶触摸屏',corpus[0],all_pages=corpus)


@pytest.mark.parametrize('req,source',[CASES[0],CASES[1],CASES[3]])
def test_three_nonnumeric_public_projections_keep_complete_source_graph_words_and_parent(pages,req,source):
    corpus=pages([native(source)]);candidate=module.named_property_candidates(req,corpus[0],all_pages=corpus)[0]
    proof=module.named_property_receipt(candidate);typed=proof['typed_projection']
    assert candidate['text']==req and proof['raw_quote']==source
    assert typed['source_body_before_projection']==source.rstrip('。；;')
    assert typed['source_graph']==proof['property_graph']
    assert typed['complete_requested_atoms_AND_verified']is True
    assert typed['raw_words_and_all_source_properties_preserved']is True
    assert corpus[0]['text'][slice(*proof['source_span'])]==source
    assert module.replay_named_property(req,corpus,proof,req)
    changed=deepcopy(proof);changed['typed_projection']['source_graph']={}
    assert not module.replay_named_property(req,corpus,changed,req)


def test_quick_prediction_is_not_a_non_numeric_projection_and_keeps_two_to_three_minutes(pages):
    req,source=CASES[2];corpus=pages([native(source)])
    candidate=module.named_property_candidates(req,corpus[0],all_pages=corpus)[0];proof=module.named_property_receipt(candidate)
    assert candidate['text']==source and '2-3分钟'in candidate['text']and'水份'in candidate['text']
    assert 'typed_projection'not in proof


@pytest.mark.parametrize('parent',['示例参数：','样例数据：'])
@pytest.mark.parametrize('req,source',[(REQ,'7英寸中文彩色智能触摸屏'),CASES[0]])
@pytest.mark.parametrize('across_page',[False,True])
def test_explicit_example_parent_is_not_a_general_commitment_on_this_or_next_physical_page(pages,parent,req,source,across_page):
    if across_page:
        corpus=pages(['型号：LOCAL-MODEL\n1、普通参数\n2、'+parent,
            '3、'+source+'\n4、其他参数'])
        selected=corpus[1]
    else:
        corpus=pages(['型号：LOCAL-MODEL\n1、'+parent+'\n技术参数：\n2、'+source+'\n3、其他参数'])
        selected=corpus[0]
    assert not module.named_property_candidates(req,selected,all_pages=corpus)

"""Independent percent/full-next-item scope guards; no response production."""
from pathlib import Path
from copy import deepcopy
import importlib.util,sys
import pytest
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tests'),str(R/'tools'),str(R/'.deps')]
from test_feature_binding_independent_round11 import local_pages
import complete_statement_scalar as h
from affirmative_closing import classify_affirmative_closing
BODY='摇床内胆为圆弧角（R角）304抑菌不锈钢，抑菌效果99.9%，拥有抑菌检测；底部可全方位防水冲洗。'
REQ=BODY.replace('效果99.9%','效果≥99.9%')
CLOSE='配备中空钢化玻璃窗，玻璃窗和门可加热。'
def text(body=BODY,closing=CLOSE,after='8、显示方式：LCD触摸屏',parent=''):
 return '投标型号：MODEL-A\n'+parent+'6、'+body+'\n7、'+closing+'\n'+after

def test_full_source_positive_retains304_point_and_all_predicates(local_pages):
 p=local_pages.page(text());c=h.complete_statement_candidates(REQ,p)[0];proof=h.complete_statement_receipt(c)
 assert c['text']==BODY and proof['claimed_body']==BODY and '≥'not in proof['claimed_body']
 assert proof['semantic_graph']['all_original_numeric_literals']==['304','99.9']
 assert proof['following_boundary']['independent_closing_grammar']['grammar']['complete_original_text']==CLOSE
 assert proof['following_boundary']['independent_closing_grammar']['next_item_boundary']['text']=='8、显示方式：LCD触摸屏'
 assert h.replay_complete_statement(REQ,[p],proof,BODY)

@pytest.mark.parametrize('closing',['配备该保护装置','采用其配套附件','配备这些附件','具有相应功能',
 '配备支持该功能的附件','采用符合其功能的材料','配备中空钢化玻璃窗，具有支持该功能的装置'])
def test_reference_is_not_an_independent_next_declaration(local_pages,closing):
 assert classify_affirmative_closing(closing)is None
 assert not h.complete_statement_candidates(REQ,local_pages.page(text(closing=closing)))

@pytest.mark.parametrize('closing',[CLOSE+'\n仅在特定样品下符合要求',CLOSE+'\n本页参数均为示例',
 '配备中空钢化玻璃窗，门开启后才可加热。','配备中空钢化玻璃窗，玻璃窗不能加热。',
 '配备中空钢化玻璃窗，玻璃窗可选配加热。','配备中空钢化玻璃窗，玻璃窗可加热至30℃。'])
def test_full_next_item_does_not_hide_conditional_negative_numeric_tail(local_pages,closing):
 assert not h.complete_statement_candidates(REQ,local_pages.page(text(closing=closing)))

@pytest.mark.parametrize('body',[BODY.replace('304','316'),BODY.replace('99.9%','99.90%'),BODY.replace('99.9%','可达99.9%'),
 BODY.replace('99.9%','0.999'),BODY.replace('拥有抑菌检测；',''),BODY.replace('底部可全方位防水冲洗。','')])
def test_no_material_value_conversion_capability_or_missing_AND(local_pages,body):
 assert not h.complete_statement_candidates(REQ,local_pages.page(text(body=body)))

@pytest.mark.parametrize('parent',['以下参数均为示例：\n','仅用于规定测试样品：\n','以下功能未提供：\n'])
def test_parent_scopes_never_reset_at_numbered_field(local_pages,parent):
 assert not h.complete_statement_candidates(REQ,local_pages.page(text(parent=parent)))

def test_missing_closing_boundary_and_ordinary_page_are_not_authority(local_pages):
 p=local_pages.page(text(after=''))
 assert not h.complete_statement_candidates(REQ,p)
 p=local_pages.page(text());p.pop('_local_source_page_receipt',None)
 # Local page receipts have an opaque private key; a fresh ordinary mapping
 # deliberately drops every runtime capability, rather than editing flags.
 ordinary={k:v for k,v in p.items()if not k.startswith('_')}
 assert not h.complete_statement_candidates(REQ,ordinary)

def test_graph_or_source_forgery_cannot_replay(local_pages):
 p=local_pages.page(text());c=h.complete_statement_candidates(REQ,p)[0];proof=h.complete_statement_receipt(c)
 for mutate in [lambda q:q['semantic_graph'].update(source_value_literal='100'),lambda q:q.update(page=True),
  lambda q:q['following_boundary']['independent_closing_grammar']['grammar'].update(complete_original_text='具有相应功能')]:
  fake=deepcopy(proof);mutate(fake);assert not h.replay_complete_statement(REQ,[p],fake,BODY)

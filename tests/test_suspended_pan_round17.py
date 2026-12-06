from copy import deepcopy
from pathlib import Path
import importlib.util,json,sys
import pytest
from test_feature_binding_independent_round11 import local_pages
from test_named_properties_independent_round13 import pages
import named_properties as h
import os
ROOT=Path(os.environ.get('BID_TEST_ROOT',str(Path(__file__).resolve().parents[1])))
REQ='秤盘：悬挂式'
SOURCE='采用至高性能的单模块传感器（量程200g，0.1mg）确保称量结果的准确性，创新的悬挂式秤盘，通过降低热量对称量单元产生的影响'

def raw(body=SOURCE,parent=''):
 return parent+'\n设备型号：MODEL-A\n1、'+body+'\n2、其他参数：明确'


def test_explicit_pan_attribute_keeps_full_sensor_declaration_without_borrowing_mass(local_pages):
 page=local_pages.page(raw(),kind='confirm');c=h.named_property_candidates(REQ,page)[0];p=h.named_property_receipt(c)
 assert c['text']==REQ and p['raw_quote']==SOURCE
 g=p['property_graph'];assert g['object']=='秤盘' and g['support_structure']=='悬挂式'
 assert 'actual_parameters'not in g and g['sensor_parameters_do_not_belong_to_pan']is True
 params=p['source_extra']['complete_original_sensor_graph']['actual_parameters']
 assert params=={'range_g':'200','unlabelled_mass_value_mg':'0.1'} and 'readability_mg'not in params
 assert p['source_extra']['complete_raw_declaration_preserved']is True
 assert p['public_projection_type']=='typed_suspended_pan_attribute'
 assert h.replay_named_property(REQ,[page],p,REQ)
 for part in p['requested_atom_AND_links']:
  assert page['text'][slice(*part['span'])]==part['raw_quote']
 assert any(a['atom']=='创新的悬挂式秤盘'for a in p['requested_atom_AND_links'])


def test_different_sensor_values_remain_sensor_values_not_public_pan_properties(local_pages):
 text=SOURCE.replace('200g','150g').replace('0.1mg','0.2mg');page=local_pages.page(raw(text),kind='confirm')
 c=h.named_property_candidates(REQ,page)[0];p=h.named_property_receipt(c)
 assert c['text']==REQ and p['raw_quote']==text
 assert p['source_extra']['complete_original_sensor_graph']['actual_parameters']=={'range_g':'150','unlabelled_mass_value_mg':'0.2'}
 assert not h.named_property_candidates(REQ+'，最大称量200g',page)
 assert not h.named_property_candidates(REQ+'，可读性0.1mg',page)

@pytest.mark.parametrize('body',[
 SOURCE.replace('悬挂式','固定式'),SOURCE.replace('悬挂式',''),SOURCE.replace('悬挂式秤盘','悬挂式传感器'),
 SOURCE.replace('创新的悬挂式秤盘','未提供悬挂式秤盘'),SOURCE.replace('创新的悬挂式秤盘','可选配悬挂式秤盘'),
 SOURCE+'，仅用于设备A',SOURCE+'（典型功能）',SOURCE.replace('0.1mg','0.1MG'),
 SOURCE.replace('（量程200g，0.1mg）',''),
 '采用单模块传感器（量程200g，0.1mg）',
 SOURCE.replace('通过降低热量对称量单元产生的影响','通过降低热量对屏幕产生的影响')])
def test_missing_pan_different_object_polarity_extra_condition_or_incomplete_source_refused(local_pages,body):
 assert not h.named_property_candidates(REQ,local_pages.page(raw(body),kind='confirm'))

@pytest.mark.parametrize('parent',['以下均为选配：','本页不提供：','仅供参考：','招标参数：','典型数据：','示例参数：',
 '以下参数均为示例：','本页参数均为样例：','样品条件：标准样品'])
def test_parent_scope_is_not_cleared_by_technical_child_heading(local_pages,parent):
 page=local_pages.page(raw(parent=parent+'\n技术参数：\n'),kind='confirm')
 assert not h.named_property_candidates(REQ,page)


def test_multiple_pan_declarations_and_unbound_negative_are_not_hidden(local_pages):
 for text in [raw()+ '\n3、另有固定式秤盘',raw().replace('2、其他参数：明确','2、'+SOURCE),
              '本页不提供秤盘\n'+raw(),raw()+'\n秤盘未提供']:
  assert not h.named_property_candidates(REQ,local_pages.page(text,kind='confirm'))


@pytest.mark.parametrize('footer',['以上参数仅供参考。','本页参数均为示例。','以上全部为选配。'])
def test_document_wide_retroactive_scope_cannot_hide_after_independent_closing_field(local_pages,footer):
 assert not h.named_property_candidates(REQ,local_pages.page(raw()+'\n'+footer,kind='confirm'))


def test_later_verified_same_original_page_global_scope_constrains_prior_pan(pages):
 corpus=pages(['设备型号：MODEL-A\n1、'+SOURCE+'\n2、其他参数：明确',
               '3、其他说明：保留\n以上参数仅供参考。'])
 assert not h.named_property_candidates(REQ,corpus[0],all_pages=corpus)


def test_ordinary_positive_sample_data_display_is_not_a_document_scope_predicate(local_pages):
 page=local_pages.page(raw()+'\n本页支持显示样例数据。',kind='confirm')
 assert h.named_property_candidates(REQ,page)


def test_previous_physical_page_true_sample_optional_scope_persists(pages):
 # Existing local model inheritance is allowed only with continuous ordinals.
 for restriction in ['以下均为选配：','以下参数均为示例：','本页参数均为样例：']:
  corpus=pages(['设备型号：MODEL-A\n1、普通参数：明确\n2、'+restriction,
                '3、'+SOURCE+'\n4、其他参数：明确'])
  assert not h.named_property_candidates(REQ,corpus[1],all_pages=corpus)


def test_typed_receipt_source_identity_and_JSON_types_cannot_be_forged(local_pages):
 page=local_pages.page(raw(),kind='confirm');c=h.named_property_candidates(REQ,page)[0];p=h.named_property_receipt(c)
 assert h.named_property_receipt({**c,'_verified_named_property_receipt':str(c['_verified_named_property_receipt'])})is None
 for name in ['property_graph','source_extra','requested_atom_AND_links','source_span','parent_context','source_model_context']:
  changed=deepcopy(p);changed[name]={'forged':True}
  assert not h.replay_named_property(REQ,[page],changed,REQ)
 changed=deepcopy(p);changed['property_graph']['sensor_parameters_do_not_belong_to_pan']=1
 assert not h.replay_named_property(REQ,[page],changed,REQ)
 assert not h.named_property_candidates(REQ,{**page,'source_column':'required'})
 assert not h.named_property_candidates(REQ,{**page,'_local_source_page_receipt':str(page['_local_source_page_receipt'])})
 assert not h.replay_named_property(REQ,[page,page],p,REQ)



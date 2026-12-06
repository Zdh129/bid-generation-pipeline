from copy import deepcopy
from pathlib import Path
import json,os
import pytest
from test_feature_binding_independent_round11 import local_pages
import sensitivity_scalar as h
ROOT=Path(os.environ.get('BID_TEST_ROOT',str(Path(__file__).resolve().parents[1])))
REQ='灵敏度偏移（标称加载下）：≤0.5mg'
SOURCE='灵敏度偏移（标称加载下）：0.5mg'

def source(body=SOURCE,parent='',after='6、最小称重值：160mg',tail=''):
 return parent+'\n投标型号：MODEL-A\n5、'+body+'\n'+after+'\n'+tail

@pytest.mark.parametrize('req,body',[(REQ,SOURCE),(REQ.replace('≤','不超过'),SOURCE),
 (REQ.replace('（','(').replace('）',')'),SOURCE.replace('0.5mg','0.5 mg'))])
def test_complete_same_load_metric_point_entails_same_mg_upper_bound(local_pages,req,body):
 page=local_pages.page(source(body),kind='confirm');c=h.sensitivity_scalar_candidates(req,page)[0];p=h.sensitivity_scalar_receipt(c)
 assert c['text']==body and p['raw_quote']==body and '≤'not in c['text']
 g=p['semantic_graph'];assert g['source_load_literal']==g['requested_load_literal']=='标称加载下'
 assert g['source_value_literal']==g['requested_value_literal']=='0.5'
 assert g['source_unit_literal']==g['requested_unit_literal']=='mg'
 assert g['source_relation']=='='and g['requested_relation']=='<='
 assert g['does_not_approve_repeatability_or_other_metrics']is True
 assert h.replay_sensitivity_scalar(req,[page],p,body)
 for part in p['parts']:assert page['text'][slice(*part['span'])]==part['raw_text']
 assert page['text'][slice(*p['following_boundary']['span'])]==p['following_boundary']['text']

@pytest.mark.parametrize('body',[
 '灵敏度偏移：0.5mg','灵敏度偏移（空载下）：0.5mg','灵敏度偏移（5%载荷下）：0.5mg',
 '灵敏度：0.5mg','灵敏度漂移（标称加载下）：0.5mg',
 SOURCE.replace('0.5','0.6'),SOURCE.replace('0.5','0.4'),SOURCE.replace('0.5','0.50'),
 SOURCE.replace('mg','MG'),SOURCE.replace('mg','Mg'),SOURCE.replace('mg','g'),SOURCE.replace('mg','m g'),
 SOURCE.replace('0.5','0. 5'),SOURCE+'（典型值）',SOURCE+'，仅适用于标准样品',
 SOURCE+'，允许误差为0.1mg',SOURCE.replace('0.5mg','≤0.5mg'),SOURCE.replace('0.5mg','0.5mg/g')])
def test_no_keyword_only_load_value_unit_case_or_qualifier_substitution(local_pages,body):
 assert not h.sensitivity_scalar_candidates(REQ,local_pages.page(source(body),kind='confirm'))

@pytest.mark.parametrize('req',[REQ.replace('≤','<'),REQ.replace('≤','≥'),REQ.replace('0.5','0.4'),
 REQ.replace('mg','MG'),REQ.replace('（标称加载下）',''),REQ.replace('标称加载下','空载下'),
 '重复性（5%载荷下）：≤0.08mg。'])
def test_request_same_object_load_nonstrict_relation_and_literal_mg_are_required(local_pages,req):
 page=local_pages.page(source(),kind='confirm');assert not h.sensitivity_scalar_candidates(req,page)

@pytest.mark.parametrize('parent',['以下均为选配：','本页不提供：','招标参数：','要求值：','典型数据：',
 '示例参数：','以下参数均为示例：','本页参数均为样例：','载荷条件：空载','样品条件：标准样品'])
def test_parent_scope_is_not_reset_by_a_technical_heading(local_pages,parent):
 page=local_pages.page(source(parent=parent+'\n技术参数：\n'),kind='confirm')
 assert not h.sensitivity_scalar_candidates(REQ,page)

@pytest.mark.parametrize('after',['仅用于设备A\n6、其他参数：明确','50.0N续说明\n6、其他参数：明确',
 '6、备注：以上数据为典型','7、其他参数：明确',''])
def test_complete_source_requires_an_independent_immediate_closing_field(local_pages,after):
 assert not h.sensitivity_scalar_candidates(REQ,local_pages.page(source(after=after),kind='confirm'))


def test_retroactive_global_note_multiple_model_or_second_metric_cannot_hide(local_pages):
 page=local_pages.page(source(tail='以上数据均为典型'),kind='confirm')
 assert not h.sensitivity_scalar_candidates(REQ,page)
 page=local_pages.page(source(tail='型号：OTHER-MODEL'),kind='confirm')
 assert not h.sensitivity_scalar_candidates(REQ,page)
 good=local_pages.page(source(),kind='confirm');other=local_pages.page(source('灵敏度偏移（标称加载下）：0.6mg'),kind='brochure')
 assert not h.sensitivity_scalar_candidates(REQ,good,all_pages=[good,other])
 assert not h.sensitivity_scalar_candidates(REQ,local_pages.page(source().replace('投标型号：MODEL-A\n',''),kind='confirm'))


def test_opaque_source_authority_identity_and_json_types_are_replayed(local_pages):
 page=local_pages.page(source(),kind='confirm');c=h.sensitivity_scalar_candidates(REQ,page)[0];p=h.sensitivity_scalar_receipt(c)
 for change in [{'source_column':'offered'},{'offered_column':False},{'_projection_source_page':True},
   {'verification_status':'needs_review'},{'needs_review':True},{'page':True},{'device_seq':True},
   {'_local_source_page_receipt':str(page['_local_source_page_receipt'])}]:
  assert not h.sensitivity_scalar_candidates(REQ,{**page,**change})
 assert h.sensitivity_scalar_receipt({**c,'_verified_sensitivity_scalar_receipt':str(c['_verified_sensitivity_scalar_receipt'])})is None
 for field in ['semantic_graph','parts','parent_context','following_boundary','source_span','source_model_context','authority_receipt']:
  altered=deepcopy(p);altered[field]={'forged':True}
  assert not h.replay_sensitivity_scalar(REQ,[page],altered,c['text'])
 altered=deepcopy(p);altered['full_object_load_literal_value_unit_AND_verified']=1
 assert not h.replay_sensitivity_scalar(REQ,[page],altered,c['text'])
 altered=deepcopy(p);altered['parent_context']['span'][0]=False
 assert not h.replay_sensitivity_scalar(REQ,[page],altered,c['text'])
 assert not h.replay_sensitivity_scalar(REQ,[page,page],p,c['text'])
 assert not h.sensitivity_scalar_candidates({'text':REQ,'device_seq':page['device_seq']+1},page)
 assert not h.sensitivity_scalar_candidates(REQ,local_pages.page(source(),kind='confirm',page=2))
 path=Path(page['source_path']);path.write_bytes(path.read_bytes()+b'\nchanged source')
 assert h.sensitivity_scalar_receipt(c)is None and not h.replay_sensitivity_scalar(REQ,[page],p,c['text'])


@pytest.mark.skipif(os.environ.get('BID_RUN_REAL_SOURCE_TESTS') != '1',
                   reason='真实资料回归须显式设置 BID_RUN_REAL_SOURCE_TESTS=1 和 BID_TEST_ROOT')
def test_actual_official461_has_one_closed_source_candidate_and_repeatability_stays_out():
 from judge_deviations import load_corpus
 reqs=json.loads((ROOT/'work/requirements.json').read_text())['tech_params'];corpus=load_corpus(ROOT/'work/att_corpus');ids=[]
 for req in reqs:
  pages=corpus[req['device_seq']]
  for page in pages:
   for c in h.sensitivity_scalar_candidates(req,page,all_pages=pages):
    p=h.sensitivity_scalar_receipt(c);assert p and h.replay_sensitivity_scalar(req,pages,p,c['text']);ids.append(req['id'])
 assert ids==['P18-5']
 assert 'P18-3'not in ids

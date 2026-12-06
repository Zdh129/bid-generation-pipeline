"""Independent source/AND, final judge and actual model freeze R18 guards."""
from copy import deepcopy
from pathlib import Path
import hashlib,json,sys
import pytest
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT.parent
sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'tools')]
from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze,save
from test_feature_binding_independent_round11 import local_pages,rewrite_case
from judge_deviations import judge_one,load_corpus
from complete_statement_scalar import complete_statement_candidates,complete_statement_receipt,replay_complete_statement
from typed_split_parts import build_typed_split_segments,replay_typed_split_segments
from display_responses import validate_segments

RAW='配备滤波器磁环，具有紫外灭菌功能；温度.转速可编程段数30段。';REQ=RAW.replace('30段','≥30段')
F='附加功能：数显限温器，传感器偏差修正，温度过冲自整定，内部参数锁定，断电参数记忆'
PIECES=[F,'内容积：≥230L。'];CAP=F.replace('断电参数记忆','断电参数\n记忆')+'内容积：230L。'

def page_text(body=RAW,parent='',following='其他参数：明确',tail=''):
 return parent+'\n设备型号：LOCAL-MODEL\n5、'+body+'\n6、'+following+'\n'+tail


def setup(case,req=REQ,body=RAW,parent='',following='其他参数：明确',tail='',expected='无偏离'):
 param=rewrite_case(case,req,page_text(body,parent,following,tail),expected_verdict=expected)
 return param,load_corpus(case['work']/'att_corpus')[91],case['judgement']

@pytest.mark.parametrize('source,req_text',[(RAW,REQ),
 ('具备数据导出功能；典型灵敏度偏移（标称加载下）：0.5mg。','具备数据导出功能；典型灵敏度偏移（标称加载下）：≤0.5mg。')])
def test_entire_complete_frame_raw_actual_point_domain_AND_and_finalfreeze(freeze_case,source,req_text):
 param,pages,j=setup(freeze_case,req_text,source)
 assert j['verdict']=='无偏离'
 top=j['verified_source_claim']
 primitive=([top['base_source_claim']]if top['protocol']=='bound_complete_frame_display_v1'else[e['verified_source_claim']for e in j['evidence']if e.get('verified_source_claim',{}).get('protocol')=='complete_statement_same_literal_scalar_v1'])
 assert len(primitive)==1;p=primitive[0]
 assert p['claimed_body']==p['raw_quote']==j['offered_source_text']==source
 top=j['verified_source_claim']
 assert top['protocol']in {'complete_statement_same_literal_scalar_v1','supported_response_normalization_v1','bound_complete_frame_display_v1'}
 if top['protocol']=='complete_statement_same_literal_scalar_v1':assert j['offered_text']==source
 elif top['protocol']=='bound_complete_frame_display_v1':
  assert top['base_semantic_result']['offered_text']==source and top['base_semantic_result']['offered_source_text']==source
  assert top['base_semantic_result']['verified_source_claim']==p and top['base_source_claim']==p
  assert top['semantic_approval']is False and top['no_general_or_worst_case_guarantee']is True
  assert top['claimed_body']==j['offered_text']==req_text and top['raw_quote']==source
  original=judge_one(param,pages,[],allow_complete_bound_display=False)
  assert original['offered_text']==source and original['verified_source_claim']==p
  for name in ['evidence','offered_components']:
   assert len(j[name])==len(top['base_semantic_result'][name])
 else:
  assert top['semantic_approval']is False and top['claimed_body']==j['offered_text']==req_text
  assert top['source_body_before_normalization']==source and top['raw_quote']==source
 assert p['semantic_graph']['complete_source_frame_key']==p['semantic_graph']['complete_requested_frame_after_relation_removal']
 assert p['semantic_graph']['unit_case_and_all_AND_members_objects_qualifiers_unchanged']is True
 assert replay_complete_statement(param,pages,p,source)
 for part in p['parts']:assert pages[0]['text'][slice(*part['span'])]==part['raw_text']
 actual=freeze(freeze_case)['clauses'][0]['effective']
 assert actual['offered_text']==j['offered_text'] and actual['offered_source_text']==source and actual['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
 if '典型'in source:assert '典型'in actual['offered_text']and p['semantic_graph']['bound_scope']=='same_declared_typical_metric'

@pytest.mark.parametrize('change',['all_removed','missing_top','missing_evidence','source_model','extra_approval','raw_part','count_value','bool_field','body','req','source_bytes'])
def test_real_freeze_rejects_all_mounted_or_wholly_removed_protocol_forgery(freeze_case,change):
 param,pages,j=setup(freeze_case);j=deepcopy(j);p=deepcopy(j['verified_source_claim']);inner=p['base_source_claim']if p['protocol']=='bound_complete_frame_display_v1'else p
 if change=='source_model':inner['source_model_context']['raw_quote']='设备型号：FOREIGN'
 elif change=='extra_approval':p['approved']=True
 elif change=='raw_part':inner['parts'][1]['raw_text']='31段'
 elif change=='count_value':inner['semantic_graph']['source_value_literal']='31'
 elif change=='bool_field':inner['semantic_graph']['public_body_keeps_original_point_not_request_bound']=1
 elif change=='body':inner['claimed_body']=REQ;j['offered_text']=REQ
 j['verified_source_claim']=deepcopy(p)
 for e in j['evidence']+j['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if change=='all_removed':
  j.pop('verified_source_claim')
  for e in j['evidence']+j['offered_components']:e.pop('verified_source_claim',None)
 elif change=='missing_top':j.pop('verified_source_claim')
 elif change=='missing_evidence':j['evidence'][0].pop('verified_source_claim',None)
 elif change=='req':j['req_text']=j['req_text'].replace('30','31')
 elif change=='source_bytes':freeze_case['supplier'].write_bytes(freeze_case['supplier'].read_bytes()+b'changed')
 j['source_claim_replay']={'protocol':'API','approved':True}
 with pytest.raises(ValueError):freeze(freeze_case,j)

@pytest.mark.parametrize('parent,tail',[('以下参数均为示例：',''),('本页参数均为样例：',''),('招标参数：',''),
 ('样品条件：标准粉末',''),('','以上参数仅供参考。'),('','以上全部为选配。')])
def test_final_judge_and_actual_freeze_keep_excluded_source_pending(freeze_case,parent,tail):
 param,pages,j=setup(freeze_case,parent=parent,tail=tail,expected='无证据待确认')
 assert not j.get('verified_source_claim')
 assert freeze(freeze_case)['clauses'][0]['effective']['verdict']=='无证据待确认'

@pytest.mark.parametrize('following',['测试条件：标准粉末样品','测量条件：25℃实验室','环境条件：标准实验室','供货范围：上述仅作功能演示'])
def test_explicit_following_scope_cannot_be_discarded_as_an_unrelated_closed_field(local_pages,following):
 page=local_pages.page(page_text(following=following))
 assert not complete_statement_candidates(REQ,page,all_pages=[page])


def test_supplied_empty_page_collection_cannot_hide_the_current_document_footer(local_pages):
 page=local_pages.page(page_text(tail='以上参数仅供参考。'))
 assert not complete_statement_candidates(REQ,page,all_pages=[])

@pytest.mark.parametrize('alter',[
 {'source_column':'required'},{'offered_column':False},{'kind':'brochure'},{'page':True},{'device_seq':True},
 {'needs_review':True},{'verification_status':'candidate'},{'_projection_source_page':True}])
def test_no_bare_or_wrong_source_role_authority(local_pages,alter):
 page=local_pages.page(page_text());assert not complete_statement_candidates(REQ,dict(page,**alter))

@pytest.mark.parametrize('source',[RAW.replace('具有紫外灭菌功能；',''),RAW.replace('滤波器磁环','滤波器'),
 RAW.replace('温度.转速','温度'),RAW.replace('30段','30个'),RAW+'仅用于指定样品。'])
def test_missing_member_or_condition_cannot_be_invented_from_request(local_pages,source):
 page=local_pages.page(page_text(source));assert not complete_statement_candidates(REQ,page)


def prepare_split(case):
 param,pages,j=setup(case,''.join(PIECES),CAP)
 case['project']['quote_row_splits']=[{'device_seq':91,'req_text':param['text'],'source_file':param['sources'][0]['file'],
  'source_sha256':param['sources'][0]['source_sha256'],'source_page':1,'parts':PIECES}]
 return param,pages,j


def test_real_frozen_split_closes_crossline_memory_and_keeps_capacity_actual_point(freeze_case):
 param,pages,j=prepare_split(freeze_case);before=deepcopy(j)
 actual=freeze(freeze_case)['clauses'][0]['effective'];s=actual['display_segments']
 assert j==before and [r['offered_text']for r in s]==[F,'内容积：230L。']
 assert [r['verdict']for r in s]==[j['verdict']]*2
 assert s[0]['typed_split_binding']['function_atom_parts'][-1]['raw_text']=='断电参数\n记忆'
 assert s[1]['offered_source_text']=='内容积：230L。'and'记忆'not in s[1]['offered_text']
 assert all(r['source_binding']==param['sources'][0]for r in s)
 assert replay_typed_split_segments(param,j,PIECES,pages,s,source_binding=param['sources'][0])
 validate_segments(actual,param['sources'])

@pytest.mark.parametrize('change',['official_page_bool','official_SHA','semantic_bool','parentproof','child_raw','child_span','function_count','child_body','source_atom','parent_raw','missingplan','parent_pending','strip_parent_proofs'])
def test_actual_freeze_rejects_unplanned_or_all_mounted_forged_layout_projection(freeze_case,change):
 param,pages,j=prepare_split(freeze_case);s=deepcopy(freeze(freeze_case)['clauses'][0]['effective']['display_segments']);j=deepcopy(j);j['display_segments']=s
 if change=='official_page_bool':s[0]['source_binding']['page']=True
 elif change=='official_SHA':s[0]['source_binding']['source_sha256']='f'*64
 elif change=='semantic_bool':s[0]['typed_split_binding']['semantic_approval']=0
 elif change=='parentproof':s[0]['typed_split_binding']['parent_source_claim_sha256']='f'*64
 elif change=='child_raw':s[1]['typed_split_binding']['child_raw_quote']='内容积：≥230L。'
 elif change=='child_span':s[1]['typed_split_binding']['child_source_span'][0]-=2
 elif change=='function_count':s[0]['typed_split_binding']['source_function_AND'].pop()
 elif change=='child_body':s[1]['offered_text']='内容积：≥200L。'
 elif change=='source_atom':s[0]['typed_split_binding']['function_atom_parts'][-1]['raw_text']='断电参数'
 elif change=='parent_raw':s[0]['typed_split_binding']['complete_parent_raw_quote']='REQUEST CLAIM'
 elif change=='missingplan':freeze_case['project']['quote_row_splits']=[]
 elif change=='parent_pending':j['verdict']='无证据待确认'
 elif change=='strip_parent_proofs':
  j.pop('verified_source_claim',None)
  for e in j['evidence']+j['offered_components']:e.pop('verified_source_claim',None)
 with pytest.raises(ValueError):freeze(freeze_case,j)


@pytest.mark.parametrize('following',['测试条件：标准粉末样品','测量条件：25℃实验室','环境条件：标准实验室','供货范围：上述仅作功能演示'])
def test_final_judge_and_real_freeze_do_not_discard_explicit_following_conditions(freeze_case,following):
 param,pages,j=setup(freeze_case,following=following,expected='无证据待确认')
 assert not j.get('verified_source_claim')
 assert freeze(freeze_case)['clauses'][0]['effective']['verdict']=='无证据待确认'

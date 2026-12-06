"""Independent actual judge/assemble/validate/freeze of complete-bound display."""
from pathlib import Path
from copy import deepcopy
import hashlib,json,sys
import pymupdf,pytest
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tools'),str(R/'tests'),str(R/'.deps')]
from bid_pipeline import freeze_model
from judge_deviations import judge_one,load_corpus
from bound_complete_frame_display import replay_bound_complete_display,normalize_complete_bound_result

def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False))
RAW='配备滤波器磁环，具有紫外灭菌功能；温度.转速可编程段数30段。'
PCT='摇床内胆为圆弧角（R角）304抑菌不锈钢，抑菌效果99.9%，拥有抑菌检测；底部可全方位防水冲洗。'
@pytest.fixture
def localcase(tmp_path):
 def make(body=RAW,unitpoint='30段',operator='≥',parent='',tail='',expected='无偏离',official_typography=False):
  root=tmp_path/'project';work=root/'work';package=root/'package';package.mkdir(parents=True,exist_ok=True);work.mkdir(exist_ok=True);source=package/'supplier.pdf'
  text=parent+'\n投标型号：MODEL-LOCAL\n5、'+body+'\n6、其他参数：明确\n'+tail
  with pymupdf.open()as pdf:
   pg=pdf.new_page();pg.insert_text((30,40),text,fontname='china-s',fontsize=8);pdf.save(source)
  digest=hashlib.sha256(source.read_bytes()).hexdigest();official=package/'official.pdf';official.write_bytes(source.read_bytes());sources=[{'file':'official.pdf','page':1,'source_sha256':digest}];request=body.replace(unitpoint,operator+unitpoint)
  if official_typography:request=request.replace('30段','30 段').replace('（R角）304','（R 角）304 ')
  p={'id':'fixture-frame','device_seq':91,'device':'测试设备','param_n':1,'index':1,'text':request,'star':False,'sources':sources,'needs_review':False}
  save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':'supplier.pdf','source_file':'supplier.pdf','path':str(source),'source_sha256':digest,'kind':'confirm','page_texts':[{'page':1,'text':text,'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
  save(work/'requirements.json',{'devices':[{'seq':91,'name':'测试设备'}],'tech_params':[p],'star_clauses':[],'counts':{'tech_params':1}});save(work/'devices.json',[{'seq':91,'name':'测试设备','params':[{'n':1,'index':1,'text':request,'star':False,'sources':sources}]}]);save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':'fixture'}})
  pages=load_corpus(work/'att_corpus')[91];row=judge_one(p,pages,[]);assert row['verdict']==expected
  case={'root':root,'work':work,'package':package,'source':source,'param':p,'pages':pages,'row':row,'project':{'deviation_policy':{'positive_as_no_deviation':True}}};return case
 return make

def freeze(c,row=None):
 save(c['work']/'deviation_judgements.json',{'judgements':[c['row']if row is None else row]});return freeze_model(c['root'],c['work'],{'package_root':str(c['package']),'attachments_dir':str(c['package'])},c['project'],input_fingerprint='e'*64)

@pytest.mark.parametrize('body,value',[(RAW,'30段'),(PCT,'99.9%')])
def test_default_judge_and_real_freeze_preserve_complete_base_point_source_AND_and_all_citations(localcase,body,value):
 c=localcase(body=body,unitpoint=value);j=c['row'];p=j['verified_source_claim'];assert p['protocol']=='bound_complete_frame_display_v1'and j['offered_text']==c['param']['text']and j['offered_source_text']==body
 base=p['base_semantic_result'];inner=p['base_source_claim'];assert inner==base['verified_source_claim']and inner['claimed_body']==body and inner['raw_quote']==body
 assert inner['semantic_graph']['public_body_keeps_original_point_not_request_bound']is True and inner['semantic_graph']['no_general_or_worst_case_guarantee']is True
 assert p['semantic_approval']is False and p['no_general_or_worst_case_guarantee']is True and p['all_original_source_AND_values_units_conditions_and_evidence_retained']is True
 assert j['verdict']==base['verdict']and j['offered_source_text']==base['offered_source_text']
 for name in ['evidence','offered_components']:
  assert len(j[name])==len(base[name])
  for prior,current in zip(base[name],j[name]):
   clean=deepcopy(current)
   if clean.get('verified_source_claim')==p:
    for key in ['verified_source_claim','source_span','source_span_basis']:
     if key in prior:clean[key]=prior[key]
     else:clean.pop(key,None)
   assert clean==prior
 assert replay_bound_complete_display(c['param'],c['pages'],p,j['offered_text'])
 actual=freeze(c)['clauses'][0]['effective'];assert actual['verified_source_claim']==p and actual['offered_text']==j['offered_text']and actual['offered_source_text']==body
 assert actual['source_claim_replay']['body_sha256']==hashlib.sha256(j['offered_text'].encode()).hexdigest()

@pytest.mark.parametrize('change',['no_top','all_removed','number','source_material','drop_AND','base_raw','base_verdict','inner_point_contract','no_worstcase','typed_bool','wrong_page','wrong_model','offset','extra_provider_approved'])
def test_all_mounted_outer_or_inner_forgery_and_derived_body_without_proof_are_rejected(localcase,change):
 c=localcase();j=deepcopy(c['row']);p=deepcopy(j['verified_source_claim'])
 if change=='number':p['display_projection']['same_value_literal']='31'
 elif change=='source_material':p['base_source_claim']['parts'][0]['raw_text']=p['base_source_claim']['parts'][0]['raw_text'].replace('滤波器磁环','滤波器')
 elif change=='drop_AND':j['offered_text']=j['offered_text'].replace('具有紫外灭菌功能；','');p['claimed_body']=j['offered_text']
 elif change=='base_raw':p['base_semantic_result']['offered_source_text']='claimed from request'
 elif change=='base_verdict':p['base_semantic_result']['verdict']='正偏离'
 elif change=='inner_point_contract':p['base_source_claim']['semantic_graph']['public_body_keeps_original_point_not_request_bound']=False
 elif change=='no_worstcase':p['no_general_or_worst_case_guarantee']=False
 elif change=='typed_bool':p['semantic_approval']=0
 elif change=='wrong_page':p['page']=True
 elif change=='wrong_model':p['base_source_claim']['source_model_context']['raw_quote']='投标型号：OTHER'
 elif change=='offset':p['display_projection']['source_insertion_offset']-=1
 elif change=='extra_provider_approved':p['approved']=True
 j['verified_source_claim']=deepcopy(p)
 for e in j['evidence']+j['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if change in {'no_top','all_removed'}:j.pop('verified_source_claim')
 if change=='all_removed':
  for e in j['evidence']+j['offered_components']:e.pop('verified_source_claim',None)
 j['source_claim_replay']={'protocol':'provider','approved':True}
 with pytest.raises(ValueError):freeze(c,j)

@pytest.mark.parametrize('parent,tail',[('以下参数均为示例：',''),('样品条件：标准粉末',''),('招标参数：',''),('','以上参数仅供参考。'),('','本节功能全部选配')])
def test_final_judge_and_real_freeze_never_upgrade_excluded_source(localcase,parent,tail):
 c=localcase(parent=parent,tail=tail,expected='无证据待确认');assert not c['row'].get('verified_source_claim');assert freeze(c)['clauses'][0]['effective']['verdict']=='无证据待确认'

def test_old_point_body_with_inner_proof_remains_valid_not_forced_to_derived_display(localcase):
 c=localcase();p=c['row']['verified_source_claim'];old=deepcopy(p['base_semantic_result']);assert old['offered_text']==RAW
 assert freeze(c,old)['clauses'][0]['effective']['offered_text']==RAW

def test_fabricated_positive_base_cannot_upgrade_pending_source(localcase):
 c=localcase(parent='本页参数均为样例：',expected='无证据待确认');fake=deepcopy(c['row']);fake.update(verdict='无偏离',offered_text=c['param']['text'],offered_source_text=RAW,source_conflict=False,needs_project_confirmation=False)
 assert normalize_complete_bound_result(c['param'],c['pages'],fake)==fake
 with pytest.raises(ValueError):freeze(c,fake)


@pytest.mark.parametrize('body,value',[(RAW,'30段'),(PCT,'99.9%')])
def test_actual_official_typography_does_not_replace_uniquely_source_derived_outer_body_at_freeze(localcase,body,value):
 c=localcase(body=body,unitpoint=value,official_typography=True);j=c['row'];expected=body.replace(value,'≥'+value)
 assert j['verified_source_claim']['protocol']=='bound_complete_frame_display_v1'
 assert j['offered_text']==expected and j['offered_text']!=c['param']['text']
 assert ''.join(j['offered_text'].split())==''.join(c['param']['text'].split())
 assert j['verified_source_claim']['base_source_claim']['claimed_body']==body and j['offered_source_text']==body
 actual=freeze(c)['clauses'][0]['effective']
 assert actual['offered_text']==expected and actual['verified_source_claim']['claimed_body']==expected
 assert actual['offered_source_text']==body and actual['verified_source_claim']['base_source_claim']['claimed_body']==body

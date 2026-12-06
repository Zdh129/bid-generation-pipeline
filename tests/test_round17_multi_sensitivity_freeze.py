"""Real staged judgement/freeze validation, without mocking model assembly."""
from copy import deepcopy
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import json,hashlib
import pytest
import judge_deviations,bid_pipeline
from test_source_multi_declarations import page,SCREEN_REQ,PORTS_REQ,SCREEN,CLEAN,PORTS
SENS_REQ='灵敏度偏移（标称加载下）：≤0.5mg'
SENS='5.灵敏度偏移（标称加载下）：0.5mg\n6.最小称量值：160mg'
CASES=[(SCREEN_REQ,SCREEN,'source_multi_declaration_v1'),(PORTS_REQ,CLEAN+PORTS,'source_multi_declaration_v1'),(SENS_REQ,SENS,'typed_sensitivity_same_load_v1')]

def save(path,obj):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(obj,ensure_ascii=False))

@pytest.fixture
def freeze_case(page,tmp_path):
 def setup(req,content,*,normalize=False):
  p=page(content);source=Path(p['source_path']);sha=p['source_sha256']
  root=tmp_path/('freeze-'+source.stem);work=root/'work';package=root/'package';package.mkdir(parents=True)
  (package/'official.pdf').write_bytes(source.read_bytes());sources=[{'file':'official.pdf','page':1,'source_sha256':sha}]
  param={'id':'staged-r17','device_seq':91,'device':'精密天平','param_n':1,'index':1,'text':req,'star':False,'needs_review':False,'sources':sources}
  save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':source.name,'path':str(source),'source_file':p['source_file'],'source_sha256':sha,
    'kind':'confirm','page_texts':[{k:p[k] for k in ('page','text','source','verification_status','needs_review')}]})
  save(work/'requirements.json',{'devices':[{'seq':91,'name':'精密天平'}],'tech_params':[param],'star_clauses':[],'counts':{'tech_params':1}})
  save(work/'devices.json',[{'seq':91,'name':'精密天平','params':[{'n':1,'index':1,'text':req,'star':False,'sources':sources}]}])
  save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':'LOCAL-MODEL'}})
  row=judge_deviations.judge_one(param,judge_deviations.load_corpus(work/'att_corpus')[91],[],allow_response_normalization=normalize)
  def freeze(row):
   save(work/'deviation_judgements.json',{'judgements':[row]})
   return bid_pipeline.freeze_model(root,work,{'package_root':str(package),'attachments_dir':str(package)},
      {'deviation_policy':{'positive_as_no_deviation':True}},input_fingerprint='c'*64)
  return row,freeze,source
 return setup

@pytest.mark.parametrize('req,content,protocol',CASES)
def test_real_freeze_keeps_actual_values_full_AND_and_typed_proof(freeze_case,req,content,protocol):
 row,freeze,_=freeze_case(req,content)
 assert row['verdict']=='无偏离' and row['verified_source_claim']['protocol']==protocol
 assert row['offered_text'] and row['offered_source_text']
 effective=freeze(row)['clauses'][0]['effective']
 assert effective['verdict']=='无偏离' and effective['offered_text']==row['offered_text']
 assert effective['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
 if req==SENS_REQ:
  assert row['offered_text']=='灵敏度偏移（标称加载下）：0.5mg'
  assert row['verified_source_claim']['semantic_graph']['source_relation']=='='
 elif req==SCREEN_REQ:
  assert '4.5英寸' in row['offered_text'] and '8种' in row['offered_text']
 else:
  assert '蓝牙选件' in row['offered_text'] and '标配' not in row['offered_text']


def test_approved_existing_normalizer_may_wrap_new_scalar_point_with_replayed_bound(freeze_case):
 row,freeze,_=freeze_case(SENS_REQ,SENS,normalize=True)
 assert row['verified_source_claim']['protocol']=='supported_response_normalization_v1'
 assert row['offered_text']==SENS_REQ
 inner=[e['verified_source_claim'] for e in row['evidence'] if e.get('verified_source_claim',{}).get('protocol')=='typed_sensitivity_same_load_v1']
 assert len(inner)==1 and inner[0]['claimed_body']=='灵敏度偏移（标称加载下）：0.5mg'
 assert '≤' not in inner[0]['raw_quote']
 assert freeze(row)['clauses'][0]['effective']['verdict']=='无偏离'
 changed=deepcopy(row);changed['evidence'][1]['verified_source_claim']['semantic_graph']['source_load_literal']='任意载荷'
 with pytest.raises(ValueError):freeze(changed)

@pytest.mark.parametrize('part',['member','count_bool','size','optional','peer_operator','parent','rawspan','model',
 'body','missing_top','pending','conflict','needs_project_confirmation','evidence_page','component_kind','requirement_extra','source_bytes'])
def test_real_multi_freeze_rejects_allmounted_fake_graph_or_scope(freeze_case,part):
 req,content,_=CASES[1] if part in ['optional','peer_operator'] else CASES[0]
 row,freeze,source=freeze_case(req,content);row=deepcopy(row);p=deepcopy(row['verified_source_claim'])
 if part=='member':p['property_graph']['programs']['listed_members'].pop()
 elif part=='count_bool':p['property_graph']['programs']['count']=True
 elif part=='size':p['property_graph']['screen']['size_raw']='7'
 elif part=='optional':p['property_graph']['Bluetooth']['standard_supply_inferred']=True
 elif part=='peer_operator':p['parent_scope_disambiguations'][0]['operator_raw_quote']='不'
 elif part=='parent':p['parent_context']['text']='以下均为示例参数：'
 elif part=='rawspan':p['all_atomic_source_spans'][0]['span'][0]+=1
 elif part=='model':p['model_binding']['source_model_raw']='OTHER-MODEL'
 elif part=='body':p['claimed_body']=row['offered_text']+'，包含LIMS并已标配供货'
 row['verified_source_claim']=deepcopy(p)
 for e in row['evidence']+row['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if part=='missing_top':row.pop('verified_source_claim')
 elif part=='pending':row['verdict']='无证据待确认'
 elif part=='conflict':row['source_conflict']=True
 elif part=='needs_project_confirmation':row['needs_project_confirmation']=True
 elif part=='evidence_page':row['evidence'][0]['page']=2
 elif part=='component_kind':row['offered_components'][0]['kind']='other'
 elif part=='requirement_extra':row['req_text']+='，且具有远程报警功能'
 elif part=='body':row['offered_text']=p['claimed_body']
 elif part=='source_bytes':source.write_bytes(source.read_bytes()+b'\nchanged original')
 with pytest.raises(ValueError):freeze(row)

@pytest.mark.parametrize('part',['load','value','unit','point_relation','source_span','body','missing_top','parent','pending','different_device'])
def test_real_sensitivity_freeze_rejects_allmount_changed_domain_or_value(freeze_case,part):
 row,freeze,_=freeze_case(SENS_REQ,SENS);p=deepcopy(row['verified_source_claim'])
 if part=='load':p['semantic_graph']['source_load_literal']='空载'
 elif part=='value':p['semantic_graph']['source_value_literal']='0.4'
 elif part=='unit':p['semantic_graph']['source_unit_literal']='MG'
 elif part=='point_relation':p['semantic_graph']['source_relation']='<='
 elif part=='source_span':p['source_span'][0]+=1
 elif part=='body':p['claimed_body']=SENS_REQ
 elif part=='parent':p['parent_context']['text']='样例数据：'
 row['verified_source_claim']=deepcopy(p)
 for e in row['evidence']+row['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if part=='body':row['offered_text']=SENS_REQ
 elif part=='missing_top':row.pop('verified_source_claim')
 elif part=='pending':row['verdict']='无证据待确认'
 elif part=='different_device':row['device_seq']=92
 with pytest.raises(ValueError):freeze(row)

@pytest.mark.parametrize('req,text',[(SCREEN_REQ,SCREEN.replace('检重称量','检查称量')),(SCREEN_REQ,SCREEN.replace('8种','9种')),
 (SCREEN_REQ,SCREEN.replace('4.5英寸彩色触摸屏','4.5英寸黑白显示屏')),(PORTS_REQ,CLEAN+PORTS.replace('蓝牙选件','蓝牙标配')),
 (SENS_REQ,SENS.replace('标称加载下','空载'))])
def test_final_judge_cannot_bypass_missing_or_wrong_domain_via_legacy(page,req,text):
 p=page(text);param={'id':'x','device_seq':91,'device':'精密天平','param_n':1,'text':req,'star':False}
 assert judge_deviations.judge_one(param,[p],[])['verdict']=='无证据待确认'

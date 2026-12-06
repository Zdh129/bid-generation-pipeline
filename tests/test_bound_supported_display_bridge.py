from copy import deepcopy
from pathlib import Path
import sys,hashlib,json
import pytest,pymupdf
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT.parent;STAGE=ROOT/'tools'
sys.path[:0]=[str(STAGE),str(ROOT/'tools'),str(ROOT/'.deps')]
import judge_deviations,bid_pipeline
from bound_supported_display import original_supported_property_result,LocalBoundSupportedDisplayReceipt
REQS=['重现性：色度（x，y）+/-0.0004（去离子水）','抗过载保护，可保护称重传感器，防止过载。','耐腐蚀外壳，防止刺激性化学物质对传感器的影响。']
SHELL='全金属外壳，防止刺激性化学物质对传感器的影响，耐腐蚀'
RAW=['重现性\n色度(x,y)\n+/-0.0004(去离子水),△E 0.4\n测量时间\n<1s',
 '22、抗过载保护，可保护称重传感器，防止过载和秤盘意外掉落。\n23、'+SHELL+'\n24、可以不借助工具轻松拆卸天平所有玻璃风罩，便于清洁天平；\n25、其他参数：明确',
 '23、'+SHELL+'\n24、可以不借助工具轻松拆卸天平所有玻璃风罩，便于清洁天平；\n25、其他参数：明确']

def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False))
@pytest.fixture
def case(tmp_path):
 def setup(n=0,raw=None,*,req_override=None,kind='confirm'):
  req=REQS[n] if req_override is None else req_override
  root=tmp_path/str(n);pkg=root/'package';pkg.mkdir(parents=True,exist_ok=True);work=root/'work';p=pkg/'supplier.pdf'
  text='技术参数确认函\n设备型号：LOCAL-MODEL\n'+(RAW[n]if raw is None else raw)
  with pymupdf.open()as doc:
   page=doc.new_page();page.insert_text((20,40),text,fontname='china-s',fontsize=8);doc.save(p)
  sha=hashlib.sha256(p.read_bytes()).hexdigest();(pkg/'official.pdf').write_bytes(p.read_bytes());sources=[{'file':'official.pdf','page':1,'source_sha256':sha}]
  param={'id':'other-project-property','device_seq':91,'device':'仪器','param_n':1,'index':1,'text':req,'star':False,'needs_review':False,'sources':sources}
  save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':p.name,'path':str(p),'source_file':'device91/'+p.name,'source_sha256':sha,'kind':kind,'page_texts':[{'page':1,'text':text,'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
  save(work/'requirements.json',{'devices':[{'seq':91,'name':'仪器'}],'tech_params':[param],'star_clauses':[],'counts':{'tech_params':1}})
  save(work/'devices.json',[{'seq':91,'name':'仪器','params':[{'n':1,'index':1,'text':req,'star':False,'sources':sources}]}])
  save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':'LOCAL-MODEL'}})
  pages=judge_deviations.load_corpus(work/'att_corpus')[91];row=judge_deviations.judge_one(param,pages,[])
  def freeze(row=row):
   save(work/'deviation_judgements.json',{'judgements':[row]})
   return bid_pipeline.freeze_model(root,work,{'package_root':str(pkg),'attachments_dir':str(pkg)},{'deviation_policy':{'positive_as_no_deviation':True}},input_fingerprint='f'*64)
  return param,pages,row,freeze,p
 return setup

@pytest.mark.parametrize('n',[0,1,2])
def test_full_old_semantics_and_inner_claim_preserved_under_changed_public_body(case,n):
 param,pages,row,freeze,_=case(n);old=original_supported_property_result(param,pages)
 assert row['verdict']==old['verdict']=='无偏离'
 p=row['verified_source_claim'];assert p['protocol']=='bound_supported_display_projection_v1'
 assert p['base_semantic_result']==old and p['base_source_claim']==old.get('verified_source_claim')
 assert row['offered_source_text']==old['offered_source_text']
 assert len(row['evidence'])==len(old['evidence']) and len(row['offered_components'])==len(old['offered_components'])
 for e,b in zip(row['evidence'],old['evidence']):
  for k,v in b.items():
   if k not in {'verified_source_claim','source_span','source_span_basis'}:assert e[k]==v
 assert row['offered_text']!=old['offered_text']
 if n==0:
  assert row['offered_text']==REQS[0] and '去离子水'in row['offered_text']
  assert '△E 0.4'in p['projection_proof']['raw_quote']
 if n==2:
  assert '全金属'in row['offered_text']and '耐腐蚀'in row['offered_text']and '刺激性化学物质'in row['offered_text']
  assert p['base_source_claim']['protocol']=='named_source_property_v1'
 effective=freeze()['clauses'][0]['effective']
 assert effective['offered_text']==row['offered_text'] and effective['verdict']==old['verdict']

@pytest.mark.parametrize('change',['old_body','old_inner','base_extra','base_value','projection_graph','projection_extra',
 'public_body','source_span','old_water','source_bytes','evidence_page','component_quote','all_removed','missing_top','pending','conflict'])
def test_real_freeze_rejects_nested_or_allmount_forgery(case,change):
 param,pages,row,freeze,source=case(0);row=deepcopy(row);p=deepcopy(row['verified_source_claim'])
 if change=='old_body':p['base_public_body']='fake original'
 elif change=='old_inner':p['base_source_claim']={'approved':True}
 elif change=='base_extra':p['base_semantic_result']['approved']=True
 elif change=='base_value':p['base_semantic_result']['offered_text']=p['base_semantic_result']['offered_text'].replace('0.0004','0.0003')
 elif change=='projection_graph':p['projection_proof']['property_graph']['value_literal']='0.0003'
 elif change=='projection_extra':p['projection_proof']['source_extra']['value_literal']='0.3'
 elif change=='public_body':p['claimed_body']=REQS[0].replace('0.0004','0.0003');row['offered_text']=p['claimed_body']
 elif change=='source_span':p['source_span'][0]+=1
 elif change=='old_water':p['base_semantic_result']['offered_source_text']=p['base_semantic_result']['offered_source_text'].replace('(去离子水)','')
 row['verified_source_claim']=deepcopy(p)
 for e in row['evidence']+row['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if change=='source_bytes':source.write_bytes(source.read_bytes()+b' changed')
 elif change=='evidence_page':row['evidence'][0]['page']=2
 elif change=='component_quote':row['offered_components'][0]['text']='fake source'
 elif change=='all_removed':
  row.pop('verified_source_claim')
  for e in row['evidence']+row['offered_components']:e.pop('verified_source_claim',None)
 elif change=='missing_top':row.pop('verified_source_claim')
 elif change=='pending':row['verdict']='无证据待确认'
 elif change=='conflict':row['source_conflict']=True
 with pytest.raises(ValueError):freeze(row)

@pytest.mark.parametrize('n',[0,1,2])
def test_unchanged_original_response_remains_valid_without_new_display_wrapper(case,n):
 param,pages,row,freeze,_=case(n);old=original_supported_property_result(param,pages)
 assert freeze(old)['clauses'][0]['effective']['offered_text']==old['offered_text']


def test_plain_approval_json_cannot_construct_the_runtime_wrapper(case):
 with pytest.raises(TypeError):LocalBoundSupportedDisplayReceipt('{"approved":true}')
 param,pages,row,freeze,_=case(2);row=deepcopy(row);row['verified_source_claim']=deepcopy(row['verified_source_claim']['base_source_claim'])
 with pytest.raises(ValueError):freeze(row)

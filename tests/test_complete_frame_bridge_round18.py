"""Isolated R18 real freeze guards. No assembly, source or replay mocking."""
from copy import deepcopy
import hashlib,json,sys
from pathlib import Path
import pymupdf,pytest
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT.parent;STAGE=ROOT/'tools'
sys.path[:0]=[str(STAGE),str(ROOT/'tools'),str(ROOT/'.deps')]
import judge_deviations,bid_pipeline
from source_claims import attest_source_page
from complete_statement_scalar import complete_statement_candidates,complete_statement_receipt
from typed_split_parts import replay_typed_split_segments
from display_responses import display_segment,validate_segments

RAW='配备滤波器磁环，具有紫外灭菌功能；温度.转速可编程段数30段。'
REQ=RAW.replace('30段','≥30 段')
FUNCTIONS='附加功能：数显限温器，传感器偏差修正，温度过冲自整定，内部参数锁定，断电参数记忆'
CAPACITY=FUNCTIONS.replace('断电参数记忆','断电参数\n记忆')+'内容积：230L。'
PIECES=[FUNCTIONS,'内容积：≥230L。']

def save(path,obj):
 path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(obj,ensure_ascii=False))

@pytest.fixture
def fixture(tmp_path):
 serial=0
 def build(req=REQ,source=RAW,parent='',tail='',*,split=False,model='MODEL-A'):
  nonlocal serial
  serial+=1;root=tmp_path/str(serial);work=root/'work';pkg=root/'package';pkg.mkdir(parents=True)
  body=parent+'\n设备型号：'+model+'\n5、'+source+'\n6、其他参数：明确\n'+tail
  p=pkg/'supplier.pdf'
  with pymupdf.open() as pdf:
   pg=pdf.new_page();pg.insert_text((20,40),body,fontname='china-s',fontsize=8);pdf.save(p)
  sha=hashlib.sha256(p.read_bytes()).hexdigest();(pkg/'official.pdf').write_bytes(p.read_bytes())
  sources=[{'file':'official.pdf','page':1,'source_sha256':sha}]
  parameter={'id':'different-project-complete','device_seq':91,'device':'仪器','param_n':1,'index':1,
      'text':req,'star':False,'needs_review':False,'sources':sources}
  save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':p.name,'path':str(p),'source_file':'device91/'+p.name,
    'source_sha256':sha,'kind':'confirm','page_texts':[{'page':1,'text':body,'source':'recognition_import',
    'verification_status':'auto_passed','needs_review':False}]})
  save(work/'requirements.json',{'devices':[{'seq':91,'name':'仪器'}],'tech_params':[parameter],'star_clauses':[],
    'counts':{'tech_params':1}})
  save(work/'devices.json',[{'seq':91,'name':'仪器','params':[{'n':1,'index':1,'text':req,'star':False,'sources':sources}]}])
  save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':model}})
  pages=judge_deviations.load_corpus(work/'att_corpus')[91]
  project={'deviation_policy':{'positive_as_no_deviation':True}}
  if split:project['quote_row_splits']=[{'device_seq':91,'req_text':req,'source_file':'official.pdf',
      'source_sha256':sha,'source_page':1,'parts':PIECES}]
  # This R18 fixture isolates the original source/base decision stage.
  # R21 default outer-display behaviour has separate true-freeze guards.
  row=judge_deviations.judge_one(parameter,pages,[],allow_response_normalization=split,allow_complete_bound_display=False)
  def freeze(row=row,project=project):
   save(work/'deviation_judgements.json',{'judgements':[row]})
   return bid_pipeline.freeze_model(root,work,{'package_root':str(pkg),'attachments_dir':str(pkg)},project,input_fingerprint='c'*64)
  return parameter,pages,row,freeze,p,project
 return build


def test_complete_frame_real_judge_and_freeze_keep_full_actual_point_and_all_AND(fixture):
 req,pages,row,freeze,_,_=fixture()
 assert row['verdict']=='无偏离'
 assert row['offered_text']==RAW and '≥' not in row['offered_text']
 assert row['offered_source_text']==RAW
 proof=row['verified_source_claim'];assert proof['protocol']=='complete_statement_same_literal_scalar_v1'
 assert proof['semantic_graph']['all_original_numeric_literals']==['30']
 assert proof['semantic_graph']['scalar_binding']['source_label_literal']=='温度.转速可编程段数'
 assert '磁环' in proof['raw_quote'] and '紫外' in proof['raw_quote']
 effective=freeze()['clauses'][0]['effective']
 assert effective['verdict']=='无偏离' and effective['offered_text']==RAW
 assert 'complete_literal_AND_frame' in effective['source_claim_replay']['checks']

@pytest.mark.parametrize('part',['missing_top','body','point','parts','parent','model','boundary','source_span',
 'source_identity','all_proof_removed','evidence_page','component_kind','pending','conflict','needs_project','source_bytes'])
def test_complete_frame_real_freeze_rejects_allmounted_forgery(fixture,part):
 req,pages,row,freeze,source,_=fixture();row=deepcopy(row);p=deepcopy(row['verified_source_claim'])
 if part=='body':p['claimed_body']=REQ
 elif part=='point':p['semantic_graph']['source_value_literal']='31'
 elif part=='parts':p['parts'][0]['raw_text']=RAW.replace('磁环','')
 elif part=='parent':p['parent_context']['text']='选配功能：'
 elif part=='model':p['source_model_context']['raw_quote']='型号：OTHER'
 elif part=='boundary':p['following_boundary']['text']='6、仅用于样品A'
 elif part=='source_span':p['source_span'][0]+=1
 elif part=='source_identity':p['source_path']='foreign.pdf'
 row['verified_source_claim']=deepcopy(p)
 for e in row['evidence']+row['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if part=='all_proof_removed':
  row.pop('verified_source_claim')
  for e in row['evidence']+row['offered_components']:e.pop('verified_source_claim',None)
 elif part=='missing_top':row.pop('verified_source_claim')
 elif part=='body':row['offered_text']=REQ
 elif part=='evidence_page':row['evidence'][0]['page']=2
 elif part=='component_kind':row['offered_components'][0]['kind']='brochure'
 elif part=='pending':row['verdict']='无证据待确认'
 elif part=='conflict':row['source_conflict']=True
 elif part=='needs_project':row['needs_project_confirmation']=True
 elif part=='source_bytes':source.write_bytes(source.read_bytes()+b'changed')
 with pytest.raises(ValueError):freeze(row)

@pytest.mark.parametrize('parent,tail',[('选配功能：',''),('要求值：',''),('示例参数：',''),
 ('样品条件：指定粉末',''),('','以上参数仅供参考。'),('','本页参数均为示例。'),('','以上全部为选配。')])
def test_final_judge_cannot_use_complete_frame_or_legacy_for_excluded_sources(fixture,parent,tail):
 req,pages,row,_,_,_=fixture(parent=parent,tail=tail)
 assert row['verdict']=='无证据待确认'
 assert 'verified_source_claim' not in row

@pytest.mark.parametrize('actual',[RAW.replace('滤波器磁环，',''),RAW.replace('具有紫外灭菌功能；',''),
 RAW.replace('温度.转速','温度'),RAW.replace('30段','31段'),RAW+'仅适用于样品A。'])
def test_new_protocol_never_supplies_missing_member_or_rewrites_value(fixture,actual):
 req,pages,row,_,_,_=fixture(source=actual)
 assert not complete_statement_candidates(req,pages[0],all_pages=pages)
 assert row.get('verified_source_claim',{}).get('protocol')!='complete_statement_same_literal_scalar_v1'


def test_plain_json_or_injected_receipt_cannot_create_complete_frame_authority(fixture):
 req,pages,row,_,_,_=fixture();c=complete_statement_candidates(req,pages[0])[0]
 p=complete_statement_receipt(c)
 assert p
 fake=json.loads(json.dumps(pages[0]));fake['approved']=True;fake['verified_source_claim']=p
 fake['_verified_complete_statement_scalar_receipt']=str(c['_verified_complete_statement_scalar_receipt'])
 assert not complete_statement_candidates(req,fake)
 res=judge_deviations.judge_one(req,[fake],[],allow_response_normalization=False)
 assert res.get('verified_source_claim',{}).get('protocol')!='complete_statement_same_literal_scalar_v1'


def test_typed_split_real_freeze_has_five_functions_and_independent_actual_capacity(fixture):
 req,pages,row,freeze,_,project=fixture(''.join(PIECES),CAPACITY,split=True)
 assert row['verdict']=='无偏离' and row['verified_source_claim']['semantic_graph']['field_shape']=='complete_function_and_capacity_numbered_declaration'
 effective=freeze()['clauses'][0]['effective'];segments=effective['display_segments']
 assert [s['offered_text'] for s in segments]==[FUNCTIONS,'内容积：230L。']
 assert all(s['verdict']==s['semantic_verdict']==row['verdict'] for s in segments)
 assert segments[0]['typed_split_binding']['function_atom_parts'][-1]['raw_text']=='断电参数\n记忆'
 assert all(s['source_binding']==req['sources'][0] for s in segments)
 assert replay_typed_split_segments(req,row,PIECES,pages,segments,source_binding=req['sources'][0])
 validate_segments(effective,req['sources'])
 assert display_segment(effective,PIECES[1],segments[1]['span'])['offered_text']=='内容积：230L。'

@pytest.mark.parametrize('part',['parent','AND','childbody','childspan','childquote','capacity','bool','official','missingplan','pending'])
def test_typed_split_freeze_rejects_injected_body_binding_or_unplanned_authority(fixture,part):
 req,pages,row,freeze,_,project=fixture(''.join(PIECES),CAPACITY,split=True)
 effective=freeze()['clauses'][0]['effective'];forged=deepcopy(row)
 forged['display_segments']=deepcopy(effective['display_segments']);segments=forged['display_segments']
 if part=='parent':segments[0]['typed_split_binding']['parent_source_claim_sha256']='f'*64
 elif part=='AND':segments[0]['typed_split_binding']['source_function_AND'].pop()
 elif part=='childbody':segments[0]['offered_text']=FUNCTIONS.replace('断电参数记忆','')
 elif part=='childspan':segments[0]['typed_split_binding']['child_source_span'][1]-=1
 elif part=='childquote':segments[0]['evidence'][0]['snippet']='伪造'
 elif part=='capacity':segments[1]['offered_text']='内容积：≥200L。'
 elif part=='bool':segments[0]['typed_split_binding']['semantic_approval']=0
 elif part=='official':segments[0]['source_binding']['page']=True
 elif part=='missingplan':project=deepcopy(project);project['quote_row_splits']=[]
 elif part=='pending':forged['verdict']='无证据待确认'
 with pytest.raises(ValueError):freeze(forged,project)


def test_uniform_two_declaration_presentation_joins_independent_predicates_with_semicolon(fixture):
 req='彩色触摸屏，内置8种应用程序，包括基础称量.计件称量.百分比称量.检重称量.统计功能等。'
 source='4.5英寸彩色触摸屏\n6、内置8种应用程序，包括基础称量.计件称量.百分比称量.检重称量.统计功能等。\n7、统计数据分析'
 # fixture adds 5、 before screen and an irrelevant 6、 after this 7 clause;
 # the source graph itself still requires the adjacent 5/6 independent pair.
 _,_,row,freeze,_,_=fixture(req,source)
 assert row['verdict']=='无偏离'
 assert row['offered_text'].startswith('4.5英寸彩色触摸屏；内置8种应用程序')
 proof=row['verified_source_claim'];assert len(proof['declarations_AND'])==2
 assert proof['property_graph']['screen']['size_raw']=='4.5'
 assert proof['property_graph']['programs']['count_raw']=='8'
 assert '\n6、' in row['offered_source_text'] and '；内置' not in row['offered_source_text']
 assert freeze()['clauses'][0]['effective']['offered_text']==row['offered_text']

"""Fictional native ambient and scanned phi sources exercise the real pipeline."""
from copy import deepcopy
from pathlib import Path
import hashlib, json, os, re, sys
import pytest, pymupdf

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'.deps')]
from source_claims import attest_source_page
from reviewed_source_facts import attach_reviewed_source_facts,reviewed_fact_receipts
from source_fact_matching import source_fact_match_candidates,source_fact_match_receipt,replay_source_fact_match
from source_fact_request_types import parse_requirement,compare_typed_values
from judge_deviations import load_corpus,judge_one,parse_explicit_deviations
from bid_pipeline import freeze_model

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def hs(s):return hashlib.sha256(s.encode()).hexdigest()
def save(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
def part(text,a,b):return {'span':[a,b],'raw_text':text[a:b],'text_sha256':hs(text[a:b])}

def ambient_bundle(root,*,prefix='',suffix='',source_value='7－31',native_value=None):
 source=root/'ambient.pdf';model='AM-17';field='工作环境：温度'+source_value+'℃，湿度80%RH以下，无腐蚀性气体'
 text='型号：'+model+'\n'+prefix+'1.'+field+'\n2.噪音：≤70db\n'+suffix
 with pymupdf.open()as pdf:
  p=pdf.new_page();p.insert_text((20,30),'环境箱\n型号：'+model,fontname='china-s',fontsize=8)
  p=pdf.new_page();p.insert_text((20,30),'型号：'+model,fontname='china-s',fontsize=8)
  for i,line in enumerate(prefix.splitlines()):p.insert_text((20,42+i*10),line,fontname='china-s',fontsize=8)
  y=55+10*len(prefix.splitlines());p.insert_text((20,y),'1. 工作环境:',fontname='china-s',fontsize=8)
  p.insert_text((110,y),'温度'+(native_value or source_value)+'℃, 湿度80%RH 以下，无腐蚀性气体',fontname='china-s',fontsize=8)
  p.insert_text((20,y+15),'2.噪音：≤70db\n'+suffix,fontname='china-s',fontsize=8)
  pdf.save(source)
 with pymupdf.open(source)as pdf:
  page1=pdf[0].get_text();native=pdf[1].get_text();lines=[]
  for block in pdf[1].get_text('dict')['blocks']:
   for ln in block.get('lines',[]):
    raw=''.join(s['text']for s in ln['spans'])
    if '工作环境' in raw or raw.startswith('温度'):
     lines.append({'text':raw,'bbox_pt':list(ln['bbox']),'direction':list(ln['dir'])})
 identity={'file':source.name,'kind':'brochure','source_file':source.name,'source_path':str(source),'source_sha256':sha(source),'page':2}
 docid=sha(source)+':p2';a=text.index(field);b=a+len(field);start=text.rfind('\n',0,a)+1;after=text.index('2.噪音')
 meta={'source_document_id':docid,'source_identity':identity,'inventory_device_seq':91,'page_text_sha256':hs(text),
  'complete_reviewed_page_text':text,'source_model_binding':{'literal_source_label':part(text,0,len('型号：'+model))},
  'other_physical_page_source_contexts':[{'physical_page':1,'text':page1,'text_sha256':hs(page1)}]}
 m=re.fullmatch(r'工作环境：温度(?P<lo>7)－(?P<hi>31)(?P<u>℃)，(?P<rh>湿度(?P<rhv>80)(?P<rhu>%RH)(?P<rhr>以下))，(?P<gas>无腐蚀性气体)',field)
 assert m
 atoms=[dict(part(text,a+m.start(g),a+m.end(g)),role=role)for role,g in [
  ('original_lower_endpoint','lo'),('original_upper_endpoint','hi'),('original_temperature_unit','u'),
  ('other_condition_RH_upper_literal','rhv'),('other_condition_RH_unit','rhu'),('other_condition_RH_relation','rhr'),('noncorrosive_gas_working_condition','gas')]]
 conditions=[{'kind':'environment_relative_humidity_limit','source_span':[a+m.start('rh'),a+m.end('rh')],'raw_text':m['rh'],
  'limit_literal':'80','unit_literal':'%RH','relation_literal':'以下'},
  {'kind':'environment_gas_condition','source_span':[a+m.start('gas'),a+m.end('gas')],'raw_text':m['gas']}]
 fid=f"source:{sha(source)}:p2:{a}-{b}:working_environment_temperature_closed_range"
 fact={'fact_id':fid,'source_document_id':docid,'source_identity':identity,'page_text_sha256':hs(text),
  'property_role':'working_environment_temperature_closed_range','property_label_literal':'温度',
  'object':{'parent_literal':'工作环境','child_literal':'温度','binding_basis':'explicit_same_declaration_parent_and_property'},
  'value':{'source_relation':'declared_closed_interval','lower_literal':'7','upper_literal':'31','unit_literal':'℃','source_separator_literal':'－'},
  'source_field':part(text,a,b),'parent_context':part(text,0,start),'following_context':part(text,after,after+len('2.噪音：≤70db')),
  'source_atoms':atoms,'explicit_conditions':conditions,'native_binding':{'native_page_text_sha256':hs(native),'native_lines':lines,
   'whole_native_text_equal_to_reviewed_transcription_claimed':False}}
 data={'schema':'draft_local_source_facts_v1','source_documents':[meta],'facts':[fact]}
 review={'schema':'independent_source_fact_review_v1','status':'source_only_passed','reviewed_fact_ids':[fid],
  'source_documents':[{'source_document_id':docid,'source_sha256':sha(source),'page':2,'page_text_sha256':hs(text)}]}
 return finish_bundle(root,source,data,review,[page1,text],'brochure')

def phi_bundle(root,*,prefix='',suffix='',marker='Φ',native=False):
 source=root/'length.pdf';model='MX-B2';field='板振幅：'+marker+'12mm（标配）。'
 text='型号：'+model+'\n'+prefix+'1.'+field+'\n2.噪音：≤70db\n'+suffix
 with pymupdf.open()as canvas:
  p=canvas.new_page();p.insert_text((20,30),text,fontname='china-s',fontsize=8)
  raster=p.get_pixmap().tobytes('png')
 with pymupdf.open()as pdf:
  p=pdf.new_page();p.insert_image(p.rect,stream=raster)
  if native:p.insert_text((20,25),'native text')
  pdf.save(source)
 a=text.index(field);b=a+len(field)
 source_identity={'file':source.name,'path':str(source),'source_file':source.name,'source_sha256':sha(source),'seq':91,'kind':'confirm'}
 values={'field_label':'板振幅','printed_marker':marker,'value':'12','unit':'mm','condition':'标配'}
 quoted={'span':[a,b],'raw_quote':field,'text_sha256':hs(field)}
 data={'schema':'source_only_closed_length_field_candidate_v1','source_identity':source_identity,'physical_page':1,
  'complete_original_page_contexts':[{'physical_page':1,'text':text,'text_sha256':hs(text)}],
  'source_field':quoted,'source_values_literal':values}
 review={'schema':'independent_source_field_review_v1','status':'source_only_passed','semantic_approval':False,
  'native_text_character_authority_claimed':False,'source_is_scanned_PDF_without_native_text':True,
  'printed_Phi_shape_retained_as_reviewed_transcription_not_native_Unicode_claim':True,
  'source_documents':[{'source_file':source.name,'source_sha256':sha(source),'page':1,'page_text_sha256':hs(text),
   'text_revision':hs(text),'actual_original_PDF_page_count':1}],
  'reviewed_complete_source_field':quoted,'literal_source_values':values}
 return finish_bundle(root,source,data,review,[text],'confirm')

def finish_bundle(root,source,data,review,texts,kind):
 fp=root/'facts.json';rp=root/'review.json';save(fp,data);review['facts_sha256']=sha(fp);save(rp,review)
 pages=[attest_source_page({'file':source.name,'source_path':str(source),'source_file':source.name,'source_sha256':sha(source),
  'device_seq':91,'page':i+1,'kind':kind,'text':t,'verification_status':'auto_passed','needs_review':False})for i,t in enumerate(texts)]
 spec={'facts_path':str(fp),'facts_sha256':sha(fp),'review_path':str(rp),'review_sha256':sha(rp)}
 return {'root':root,'source':source,'facts_path':fp,'review_path':rp,'spec':spec,'data':data,'review':review,'pages':pages,'kind':kind}

def attached(c):return attach_reviewed_source_facts(c['root'],{91:c['pages']},[c['spec']])[91]
def candidates(text,pages):return [c for p in pages for c in source_fact_match_candidates({'device_seq':91,'text':text},p,all_pages=pages)]

def modelcase(c,text,other=None):
 root=c['root'];work=root/'work';work.mkdir();(work/'att_corpus').mkdir();(work/'r9').mkdir()
 official=root/'official.pdf'
 with pymupdf.open()as pdf:
  p=pdf.new_page();p.insert_text((20,30),text,fontname='china-s');pdf.save(official)
 sources=[{'file':official.name,'page':1,'source_sha256':sha(official)}]
 req={'id':'fictional-role','device_seq':91,'device':'虚构仪器','param_n':1,'index':1,'text':text,'star':False,'needs_review':False,'sources':sources}
 save(work/'att_corpus/eq91_base.json',{'seq':91,'file':c['source'].name,'source_file':c['source'].name,'path':str(c['source']),
  'source_sha256':sha(c['source']),'kind':c['kind'],'page_texts':[{'page':p['page'],'text':p['text'],'verification_status':'auto_passed','needs_review':False,'source':'recognition_import'}for p in c['pages']]})
 if other:
  source=root/'other.pdf'
  with pymupdf.open()as pdf:
   p=pdf.new_page();p.insert_text((20,30),other,fontname='china-s');pdf.save(source)
  save(work/'att_corpus/eq91_other.json',{'seq':91,'file':source.name,'source_file':source.name,'path':str(source),'source_sha256':sha(source),'kind':'confirm',
   'page_texts':[{'page':1,'text':other,'verification_status':'auto_passed','needs_review':False,'source':'recognition_import'}]})
 save(work/'requirements.json',{'devices':[{'seq':91,'name':req['device']}],'tech_params':[req],'star_clauses':[],'counts':{'tech_params':1}})
 save(work/'devices.json',[{'seq':91,'name':req['device'],'params':[{'n':1,'index':1,'text':text,'star':False,'sources':sources}]}])
 save(work/'r9/brand_model_r9.json',{'91':{'brand':'fictional','model':'fictional'}})
 project={'deviation_policy':{'positive_as_no_deviation':True},'source_fact_packs':[c['spec']]}
 pages=load_corpus(work/'att_corpus',source_fact_packs=[c['spec']])[91]
 row=judge_one(req,pages,parse_explicit_deviations(pages))
 def freeze(actual=row):
  save(work/'deviation_judgements.json',{'judgements':[actual]})
  return freeze_model(root,work,{'package_root':str(root),'attachments_dir':str(root)},project,input_fingerprint='a'*64)
 return req,pages,row,freeze

@pytest.mark.parametrize('kind',['ambient','phi'])
def test_real_judge_and_freeze_retain_whole_source_values(tmp_path,kind):
 c=ambient_bundle(tmp_path)if kind=='ambient'else phi_bundle(tmp_path)
 req,pages,row,freeze=modelcase(c,'工作环境温度：+7～31℃'if kind=='ambient'else'板振幅：Ф12mm（标配）。')
 assert row['verdict']=='无偏离';proof=row['verified_source_claim'];assert proof['protocol']=='reviewed_source_fact_match_v1'
 assert row['offered_source_text']==proof['raw_quote'] and row['offered_text']==proof['claimed_body']
 if kind=='ambient':assert '80%RH以下，无腐蚀性气体'in row['offered_text']
 else:assert row['offered_text']=='板振幅：Φ12mm（标配）。'and proof['source_graph']['source_text_authority']=='reviewed_scanned_PDF_transcription_not_native_Unicode'
 assert freeze()['clauses'][0]['effective']['verdict']=='无偏离'

@pytest.mark.parametrize('kind',['ambient','phi'])
@pytest.mark.parametrize('change',['value','unit','role','condition','raw','model','comparison_bool','native_claim','missing_top','all_removed'])
def test_all_mounted_new_role_forgery_never_freezes(tmp_path,kind,change):
 c=ambient_bundle(tmp_path)if kind=='ambient'else phi_bundle(tmp_path)
 req,pages,row,freeze=modelcase(c,'工作环境温度：+7～31℃'if kind=='ambient'else'板振幅：Ф12mm（标配）。');row=deepcopy(row);p=deepcopy(row['verified_source_claim'])
 if change=='value':p['source_graph']['lower_literal'if kind=='ambient'else'value']='0'
 elif change=='unit':p['source_graph']['unit_dimension'if kind=='ambient'else'unit']='other'
 elif change=='role':p['request_graph']['kind']='drying_temperature_range'
 elif change=='condition':p['source_graph']['source_environment_conditions'if kind=='ambient'else'qualifiers']=[]
 elif change=='raw':p['raw_quote']='cropped source'
 elif change=='model':p['local_source_fact']['source_model_literal']='OTHER'
 elif change=='comparison_bool':p['comparison']['within_requested_bounds']=1
 elif change=='native_claim':p['source_graph']['native_Unicode_authority']=True
 row['verified_source_claim']=deepcopy(p)
 for e in row['evidence']+row['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if change in {'missing_top','all_removed'}:row.pop('verified_source_claim')
 if change=='all_removed':
  for e in row['evidence']+row['offered_components']:e.pop('verified_source_claim',None)
 with pytest.raises(ValueError):freeze(row)

@pytest.mark.parametrize('text',['温度范围：7～31℃','干燥温度范围：7～31℃','温度分辨率：0.1℃','湿度偏差：±3%RH','工作环境温度：7～31%RH','工作环境温度：7～31℃且配备报警'])
def test_ambient_role_cannot_supply_other_properties(tmp_path,text):
 assert not candidates(text,attached(ambient_bundle(tmp_path)))

@pytest.mark.parametrize('text',['振幅：Ф12mm（标配）','板振幅：Ф12MM（标配）','板振幅：Ф1.2cm（标配）','板振幅：Ф24mm（标配）',
 '板振幅：Ф12mm','板振幅：Ф12mm（选配）','板振幅：12mm（标配）','直径：Ф12mm（标配）'])
def test_phi_only_complete_same_label_value_unit_condition(tmp_path,text):
 assert not candidates(text,attached(phi_bundle(tmp_path)))

@pytest.mark.parametrize('kind',['ambient','phi'])
@pytest.mark.parametrize('prefix,suffix',[('招标要求：\n',''),('以下参数为选配：\n',''),('','以上参数仅供参考'),('','本节功能全部选配')])
def test_ancestor_and_whole_document_withdraw_new_roles(tmp_path,kind,prefix,suffix):
 c=ambient_bundle(tmp_path,prefix=prefix,suffix=suffix)if kind=='ambient'else phi_bundle(tmp_path,prefix=prefix,suffix=suffix)
 req,pages,row,freeze=modelcase(c,'工作环境温度：+7～31℃'if kind=='ambient'else'板振幅：Ф12mm（标配）')
 assert row['verdict']not in {'无偏离','正偏离','响应'}
 assert freeze()['clauses'][0]['effective']['verdict']not in {'无偏离','正偏离','响应'}

@pytest.mark.parametrize('kind,other',[
 ('phi','型号：MX-B2\n板振幅：Φ13mm（标配）'),('phi','型号：MX-B2\n板振幅：13mm（标配）'),
 ('phi','型号：MX-B2\n板振幅，仅用于演示'),('phi','型号：MX-B2\n板振幅无法提供'),
 ('ambient','型号：AM-17\n工作环境温度：8－31℃'),('ambient','型号：AM-17\n工作环境温度仅供选配'),
 ('ambient','型号：AM-17\n工作环境：温度7－31℃，湿度70%RH以下，无腐蚀性气体')])
def test_same_model_other_source_conflict_or_limited_claim_cannot_be_stripped(tmp_path,kind,other):
 c=ambient_bundle(tmp_path)if kind=='ambient'else phi_bundle(tmp_path)
 req,pages,row,freeze=modelcase(c,'工作环境温度：+7～31℃'if kind=='ambient'else'板振幅：Ф12mm（标配）',other)
 assert row['verdict']not in {'无偏离','正偏离','响应'}
 assert freeze()['clauses'][0]['effective']['verdict']not in {'无偏离','正偏离','响应'}
 fake=deepcopy(row);fake.update(verdict='无偏离',needs_project_confirmation=False,source_conflict=False)
 fake.pop('verified_source_claim',None)
 for e in fake['evidence']+fake['offered_components']:e.pop('verified_source_claim',None)
 with pytest.raises(ValueError):freeze(fake)

@pytest.mark.parametrize('other',['型号：MX-B20\n板振幅：Φ13mm（标配）','型号：MX-C2\n板振幅无法提供',
 '型号：MX-B2\n蓝牙模块仅供选配，板振幅：Φ12mm（标配）'])
def test_unrelated_models_and_bluetooth_do_not_supply_or_withdraw_phi(tmp_path,other):
 c=phi_bundle(tmp_path);req,pages,row,freeze=modelcase(c,'板振幅：Ф12mm（标配）',other)
 cs=candidates(req['text'],pages);assert len(cs)==1 and source_fact_match_receipt(cs[0])
 assert cs[0]['text']=='板振幅：Φ12mm（标配）。'
 if '无法提供'in other:
  # The pre-existing generic judge conservatively blocks same-device denial.
  # This new source-fact role must not relax that separate negative gate.
  assert row['verdict']=='无证据待确认'
  # Pending typed diagnostics can either remain pending or be rejected by
  # the existing top-claim ownership gate. Neither outcome may publish a
  # positive claim; relaxing that separate gate is outside this role adapter.
  try: model=freeze()
  except ValueError as exc: assert 'SourceClaim冻结失败'in str(exc)
  else: assert model['clauses'][0]['effective']['verdict']=='无证据待确认'
 else:
  assert row['verdict']=='无偏离'and row['offered_text']=='板振幅：Φ12mm（标配）。'
  assert freeze()['clauses'][0]['effective']['verdict']=='无偏离'

def test_phi_scan_cannot_borrow_native_character_authority(tmp_path):
 c=phi_bundle(tmp_path,native=True)
 with pytest.raises(ValueError):attached(c)

def test_ambient_native_values_cannot_just_follow_reviewed_text(tmp_path):
 c=ambient_bundle(tmp_path,native_value='8－31')
 with pytest.raises(ValueError):attached(c)

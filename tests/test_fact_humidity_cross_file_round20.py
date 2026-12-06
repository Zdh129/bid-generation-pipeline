"""A real native single-model RH table and a competing original file."""
from pathlib import Path
from copy import deepcopy
import sys,json,hashlib
import pytest,pymupdf
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tests'),str(R/'tools'),str(R/'.deps')]
import judge_deviations as j
from bid_pipeline import freeze_model
from source_fact_matching import source_fact_match_candidates

def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def tsha(t):return hashlib.sha256(t.encode()).hexdigest()

@pytest.fixture
def rhcase(tmp_path):
 source=tmp_path/'native-table.pdf';raw='型号\t控湿范围%RH\nHSD-150\t40%-95%'
 with pymupdf.open()as pdf:
  pg=pdf.new_page(width=500,height=600)
  for text,xy in [('控湿范',(330,400)),('围％RH',(330,414)),('HSD-150',(90,450)),('40％-95%',(330,450))]:pg.insert_text(xy,text,fontname='china-s',fontsize=9)
  pdf.save(source)
 with pymupdf.open(source)as pdf:
  native=pdf[0].get_text();lines=[{'text':''.join(s['text']for s in line['spans']),'bbox_pt':list(line['bbox']),'direction':list(line['dir'])}for block in pdf[0].get_text('dict')['blocks']for line in block.get('lines',[])if ''.join(s['text']for s in line['spans']).strip()]
 assert [x['text']for x in lines]==['控湿范','围％RH','HSD-150','40％-95%']
 identity={'file':source.name,'source_file':source.name,'source_path':str(source),'source_sha256':sha(source),'page':1,'kind':'brochure'}
 def part(a,b,role):return {'span':[a,b],'raw_text':raw[a:b],'text_sha256':tsha(raw[a:b]),'role':role}
 model=raw.index('HSD-150');value=raw.index('40%');head=raw.index('控湿范围')
 role='explicit_header_bound_humidity_control_range';fid=f"source:{sha(source)}:p1:0-{len(raw)}:{role}";did=sha(source)+':p1'
 meta={'source_document_id':did,'inventory_device_seq':91,'source_identity':identity,'page_text_sha256':tsha(raw),'complete_reviewed_page_text':raw,
  'source_model_binding':{'literal_source_model':'HSD-150','literal_row_model_part':part(model,model+7,'model'),'single_row_count':1,'does_not_confirm_project_model':True},'other_physical_page_source_contexts':[]}
 fact={'fact_id':fid,'source_document_id':did,'source_identity':identity,'page_text_sha256':tsha(raw),'property_role':role,'object':{'source_object_literal':'控湿'},'property_label_literal':'控湿范围',
  'value':{'source_relation':'declared_closed_interval','lower_literal':'40','upper_literal':'95','endpoint_unit_literals_in_reviewed_text':['%','%'],
   'header_unit_literal_in_reviewed_text':'%RH','header_unit_literal_in_native_source':'％RH','source_separator_literal':'-'},
  'source_field':part(0,len(raw),'field'),'source_atoms':[part(head,head+7,'exact_column_header_and_unit'),part(value,value+7,'same_model_row_interval_cell'),part(model,model+7,'source_row_model_not_project_selection')],
  'explicit_conditions':[],'parent_context':part(0,0,'parent'),'following_context':part(len(raw),len(raw),'EOF'),
  'native_binding':{'whole_native_text_equal_to_reviewed_transcription_claimed':False,'native_page_text_sha256':tsha(native),'native_lines':lines}}
 facts=tmp_path/'facts.json';review=tmp_path/'review.json';save(facts,{'schema':'draft_local_source_facts_v1','source_documents':[meta],'facts':[fact]})
 save(review,{'schema':'independent_source_fact_review_v1','status':'source_only_passed','facts_sha256':sha(facts),'reviewed_fact_ids':[fid],'synthetic_fixture_not_real_source_approval':True,
  'source_documents':[{'source_document_id':did,'source_sha256':sha(source),'page':1,'page_text_sha256':tsha(raw)}]})
 spec=[{'facts_path':str(facts),'facts_sha256':sha(facts),'review_path':str(review),'review_sha256':sha(review)}];work=tmp_path/'work'
 save(work/'att_corpus/eq91_brochure.json',{'seq':91,'file':source.name,'source_file':source.name,'path':str(source),'source_sha256':sha(source),'kind':'brochure',
  'page_texts':[{'page':1,'text':raw,'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
 official=tmp_path/'official.pdf';official.write_bytes(source.read_bytes());sources=[{'file':official.name,'page':1,'source_sha256':sha(official)}]
 req={'id':'humidity-fixture','device_seq':91,'device':'恒温恒湿箱','param_n':1,'index':1,'text':'控湿范围：40～95%RH','star':False,'needs_review':False,'sources':sources}
 save(work/'requirements.json',{'devices':[{'seq':91,'name':req['device']}],'tech_params':[req],'star_clauses':[],'counts':{'tech_params':1}})
 save(work/'devices.json',[{'seq':91,'name':req['device'],'params':[{'n':1,'index':1,'text':req['text'],'star':False,'sources':sources}]}]);save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':'fixture'}})
 def judge():
  ps=j.load_corpus(work/'att_corpus',source_fact_packs=spec)[91]
  return ps,j.judge_one(req,ps,[])
 def freeze(row):
  save(work/'deviation_judgements.json',{'judgements':[row]})
  return freeze_model(tmp_path,work,{'package_root':str(tmp_path),'attachments_dir':str(tmp_path)},
   {'source_fact_packs':spec,'deviation_policy':{'positive_as_no_deviation':True}},input_fingerprint='a'*64)
 return tmp_path,work,req,judge,freeze


def test_native_RH_header_and_unique_model_point_range_can_freeze_with_full_source_graph(rhcase):
 root,work,req,judge,freeze=rhcase;ps,row=judge();assert row['verdict']=='无偏离'and row['offered_text']=='控湿范围：40%-95%RH'
 assert row['verified_source_claim']['source_graph']['native_header_raw']=='控湿范围％RH'
 assert freeze(row)['clauses'][0]['effective']['offered_text']==row['offered_text']

@pytest.mark.parametrize('competing',['控湿范围：50-85%RH','湿度控制范围：50-85%RH','本机无法提供控湿范围','本机无法提供湿度控制范围'])
def test_cross_original_RH_denial_or_explicit_interval_conflict_withdraws_fact_and_old_proofless_positive(rhcase,competing):
 root,work,req,judge,freeze=rhcase;ps,old=judge();source=root/'competing.pdf';text='型号：HSD-150\n'+competing
 with pymupdf.open()as pdf:
  pg=pdf.new_page();pg.insert_text((20,40),text,fontname='china-s',fontsize=9);pdf.save(source)
 save(work/'att_corpus/eq91_competing.json',{'seq':91,'file':source.name,'source_file':source.name,'path':str(source),'source_sha256':sha(source),'kind':'confirm',
  'page_texts':[{'page':1,'text':text,'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
 ps,row=judge();assert not [c for p in ps for c in source_fact_match_candidates(req,p,all_pages=ps)]
 assert row['verdict']not in {'无偏离','正偏离','响应'}and freeze(row)['clauses'][0]['effective']['verdict']not in {'无偏离','正偏离','响应'}
 forged=deepcopy(old);forged.pop('verified_source_claim',None)
 for e in forged['evidence']+forged['offered_components']:e.pop('verified_source_claim',None)
 with pytest.raises(ValueError):freeze(forged)

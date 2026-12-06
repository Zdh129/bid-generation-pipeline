"""Independent default judge and actual model-freeze tests for source facts."""
from pathlib import Path
from copy import deepcopy
import hashlib,json,sys
import pymupdf,pytest
R=Path(__file__).resolve().parents[1];BR=R/'tools'
sys.path[:0]=[str(R/'tests'),str(BR),str(R/'.deps')]
from test_source_fact_match_freeze import modelcase,localcase,save,sha
sys.path.insert(0,str(BR))
from judge_deviations import judge_one,load_corpus
from bid_pipeline import freeze_model
from source_fact_matching import source_fact_match_candidates,source_fact_match_receipt,KEY

def test_actual_freeze_source_only_authority_does_not_replace_request_math(modelcase):
 c,req,pages,j,freeze=modelcase;p=j['verified_source_claim'];assert j['verdict']=='无偏离'
 assert p['protocol']=='reviewed_source_fact_match_v1'and p['semantic_approval_from_source_review']is False
 assert p['local_source_fact']['source_fact_only_no_bid_semantic_approval']is True
 assert j['offered_text']=='干燥温度范围：40-230℃，温度调节增量：1℃'
 m=freeze();f=m['clauses'][0]['effective'];assert f['offered_text']==j['offered_text']and f['offered_source_text']==p['raw_quote']

@pytest.mark.parametrize('mutation',['model','graph_value','graph_unit','extra_increment','comparison_type','comparison_value','sample','approval',
 'review_ID','raw_field','whole_parent','request_graph','missing_top','all_removed'])
def test_fully_mounted_forged_source_fact_proof_does_not_freeze(modelcase,mutation):
 c,req,pages,j,freeze=modelcase;j=deepcopy(j);p=deepcopy(j['verified_source_claim'])
 if mutation=='model':p['local_source_fact']['source_model_literal']='ANOTHER-MODEL'
 elif mutation=='graph_value':p['source_graph']['upper_literal']='240'
 elif mutation=='graph_unit':p['source_graph']['unit_dimension']='relative_humidity_percent'
 elif mutation=='extra_increment':p['source_graph']['independent_increment_literal']='0.1'
 elif mutation=='comparison_type':p['comparison']['within_requested_bounds']=1
 elif mutation=='comparison_value':p['comparison']['within_requested_bounds']=False
 elif mutation=='sample':p['source_graph']['sample_material_word']='去离子水样'
 elif mutation=='approval':p['approved']=True
 elif mutation=='review_ID':p['local_source_fact']['fact_id']='provider-approved'
 elif mutation=='raw_field':p['raw_quote']=p['raw_quote'].replace('230','240')
 elif mutation=='whole_parent':p['parent_context']['raw_text']=''
 elif mutation=='request_graph':p['request_graph']['lower_literal']='0'
 j['verified_source_claim']=deepcopy(p)
 for e in j['evidence']+j['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if mutation=='missing_top':j.pop('verified_source_claim')
 elif mutation=='all_removed':
  j.pop('verified_source_claim')
  for e in j['evidence']+j['offered_components']:e.pop('verified_source_claim',None)
 with pytest.raises(ValueError):freeze(j)

def test_request_object_AND_review_status_and_device_are_not_provider_flags(modelcase):
 c,req,pages,j,freeze=modelcase
 for request in [dict(req,device_seq=True),dict(req,device_seq=92),dict(req,needs_review=True),
  dict(req,text='温度分辨率：1℃'),dict(req,text='温度范围：40-230℃，且具有报警功能')]:
  assert not source_fact_match_candidates(request,pages[0],all_pages=pages)
 candidates=source_fact_match_candidates(req,pages[0],all_pages=pages);assert candidates
 assert not source_fact_match_receipt(dict(candidates[0],**{KEY:str(candidates[0][KEY])}))

def with_following_page(case,second):
 c,req,pages,j,freeze=case;source=c['source'];text=c['page']['text'];root=c['root'];work=root/'work'
 with pymupdf.open()as pdf:
  for value in [text,second]:
   pg=pdf.new_page();pg.insert_text((20,40),value,fontname='china-s',fontsize=8)
  blob=pdf.tobytes()
 source.write_bytes(blob);newsha=sha(source);d=deepcopy(c['data']);meta=d['source_documents'][0];fact=d['facts'][0]
 meta['source_identity']['source_sha256']=newsha;fact['source_identity']['source_sha256']=newsha
 docid=newsha+':p1';meta['source_document_id']=docid;fact['source_document_id']=docid
 a,b=fact['source_field']['span'];fid=f"source:{newsha}:p1:{a}-{b}:{fact['property_role']}";fact['fact_id']=fid
 tsha=lambda s:hashlib.sha256(s.encode()).hexdigest()
 meta['other_physical_page_source_contexts']=[{'physical_page':2,'text':second,'text_sha256':tsha(second),'existing_local_review_status':'auto_passed','existing_needs_review':False}]
 save(c['facts_path'],d);review={'schema':'independent_source_fact_review_v1','status':'source_only_passed','facts_sha256':sha(c['facts_path']),
  'reviewed_fact_ids':[fid],'human_review_claimed':False,'synthetic_review_fixture_not_a_real_source_approval':True,
  'source_documents':[{'source_document_id':docid,'source_sha256':newsha,'page':1,'page_text_sha256':tsha(text)}]}
 save(c['review_path'],review);spec=[{'facts_path':str(c['facts_path']),'facts_sha256':sha(c['facts_path']),'review_path':str(c['review_path']),'review_sha256':sha(c['review_path'])}]
 save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':source.name,'path':str(source),'source_file':source.name,'source_sha256':newsha,'kind':'confirm',
  'page_texts':[{'page':n,'text':value,'source':'recognition_import','verification_status':'auto_passed','needs_review':False}for n,value in enumerate([text,second],1)]})
 ps=load_corpus(work/'att_corpus',source_fact_packs=spec)[91];row=judge_one(req,ps,[])
 def realfreeze(row=row):
  save(work/'deviation_judgements.json',{'judgements':[row]})
  return freeze_model(root,work,{'package_root':str(root),'attachments_dir':str(root)},
   {'deviation_policy':{'positive_as_no_deviation':True},'source_fact_packs':spec},input_fingerprint='a'*64)
 return row,realfreeze

@pytest.mark.parametrize('negative',['本机不支持干燥温度范围','本机无法提供干燥温度范围','本机未包含干燥温度范围','本机不配置干燥温度范围'])
def test_later_verified_same_original_same_object_denial_is_not_ignored(modelcase,negative):
 row,freeze=with_following_page(modelcase,negative)
 assert row['verdict']not in {'无偏离','正偏离','响应'}
 assert freeze()['clauses'][0]['effective']['verdict']not in {'无偏离','正偏离','响应'}

@pytest.mark.parametrize('second',['以上所有参数仅供参考','前述参数均为示例','本节功能全部选配'])
def test_later_explicit_documentwide_qualified_source_does_not_become_a_promise(modelcase,second):
 row,freeze=with_following_page(modelcase,second)
 assert row['verdict']not in {'无偏离','正偏离','响应'}
 assert freeze()['clauses'][0]['effective']['verdict']not in {'无偏离','正偏离','响应'}

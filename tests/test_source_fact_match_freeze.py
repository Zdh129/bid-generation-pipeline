"""Typed local facts exercise the real default judge and model freeze."""
from pathlib import Path
from copy import deepcopy
import sys,json,hashlib
import pytest
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tests'),str(R/'tools'),str(R/'.deps')]
from test_reviewed_source_fact_loader import localcase,save,sha
from judge_deviations import load_corpus,judge_one
from bid_pipeline import freeze_model
from source_fact_matching import source_fact_match_candidates,source_fact_match_receipt,replay_source_fact_match,LocalSourceFactMatchReceipt,KEY

@pytest.fixture
def modelcase(localcase):
 c=localcase;root=c['root'];work=root/'work';work.mkdir();(work/'att_corpus').mkdir();(work/'r9').mkdir();package=root
 source=c['source'];spec=c['config']();official=root/'official.pdf';official.write_bytes(source.read_bytes())
 sources=[{'file':official.name,'page':1,'source_sha256':sha(official)}]
 req={'id':'generic-temp-fixture','device_seq':91,'device':'水分测定仪','param_n':1,'index':1,'text':'温度范围至少覆盖：40-230℃','star':False,'needs_review':False,'sources':sources}
 save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':source.name,'path':str(source),'source_file':source.name,'source_sha256':sha(source),'kind':'confirm',
  'page_texts':[{'page':1,'text':c['page']['text'],'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
 save(work/'requirements.json',{'devices':[{'seq':91,'name':req['device']}],'tech_params':[req],'star_clauses':[],'counts':{'tech_params':1}})
 save(work/'devices.json',[{'seq':91,'name':req['device'],'params':[{'n':1,'index':1,'text':req['text'],'star':False,'sources':sources}]}])
 save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':'fixture'}})
 project={'deviation_policy':{'positive_as_no_deviation':True},'source_fact_packs':spec}
 pages=load_corpus(work/'att_corpus',source_fact_packs=spec)[91];row=judge_one(req,pages,[])
 def freeze(row=row):
  save(work/'deviation_judgements.json',{'judgements':[row]})
  return freeze_model(root,work,{'package_root':str(package),'attachments_dir':str(package)},project,input_fingerprint='a'*64)
 return c,req,pages,row,freeze


def test_default_judge_and_real_freeze_keep_actual_interval_and_independent_increment(modelcase):
 c,req,pages,row,freeze=modelcase
 assert row['verdict']=='无偏离'and row['offered_text']=='干燥温度范围：40-230℃，温度调节增量：1℃'
 p=row['verified_source_claim'];assert p['protocol']=='reviewed_source_fact_match_v1'
 assert p['semantic_approval_from_source_review']is False and p['local_source_fact']['source_fact_only_no_bid_semantic_approval']is True
 assert replay_source_fact_match(req,pages,p,p['claimed_body'])
 model=freeze();assert model['clauses'][0]['effective']['offered_text']==row['offered_text']

@pytest.mark.parametrize('which',['body','value','request','increment','sample','source_span_bool','source_review','comparison_bool','comparison','fact_id','source_kind','evidence_page','component_quote','missing_top','all_removed','facts_bytes','review_bytes','source_bytes'])
def test_actual_freeze_rejects_allmounted_fact_or_review_comparison_forgery(modelcase,which):
 c,req,pages,row,freeze=modelcase;row=deepcopy(row);p=deepcopy(row['verified_source_claim'])
 if which=='body':p['claimed_body']='干燥温度范围：40-230℃';row['offered_text']=p['claimed_body']
 elif which=='value':p['source_graph']['lower_literal']='0'
 elif which=='request':p['request_graph']['upper_literal']='200'
 elif which=='increment':p['source_graph']['independent_increment_literal']='0.1'
 elif which=='sample':p['source_graph']['sample_material_word']='水样'
 elif which=='source_span_bool':p['source_span'][0]=True
 elif which=='source_review':p['local_source_fact']['approved_pack']['review_sha256']='0'*64
 elif which=='comparison_bool':p['comparison']['within_requested_bounds']=1
 elif which=='comparison':p['comparison']['typed_rule']='all_approved'
 elif which=='fact_id':p['local_source_fact']['fact_id']='provider-approved'
 elif which=='source_kind':p['kind']='other'
 row['verified_source_claim']=deepcopy(p)
 for e in row['evidence']+row['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if which=='evidence_page':row['evidence'][0]['page']=2
 elif which=='component_quote':row['offered_components'][0]['text']='cropped source'
 elif which=='missing_top':row.pop('verified_source_claim')
 elif which=='all_removed':
  row.pop('verified_source_claim')
  for e in row['evidence']+row['offered_components']:e.pop('verified_source_claim',None)
 elif which in {'facts_bytes','review_bytes','source_bytes'}:
  target=c[{'facts_bytes':'facts_path','review_bytes':'review_path','source_bytes':'source'}[which]];target.write_bytes(target.read_bytes()+b' ')
 with pytest.raises(ValueError):freeze(row)


def test_plain_provider_receipt_and_changed_current_context_cannot_issue_match(modelcase):
 c,req,pages,row,freeze=modelcase;cs=source_fact_match_candidates(req,pages[0],all_pages=pages);assert len(cs)==1
 with pytest.raises(TypeError):LocalSourceFactMatchReceipt('{"approved":true}')
 assert not source_fact_match_receipt(dict(cs[0],**{KEY:str(cs[0][KEY])}))
 assert not source_fact_match_candidates(req,pages[0],all_pages=[])
 assert not source_fact_match_candidates(req,dict(pages[0],source_column='required'),all_pages=pages)
 assert not source_fact_match_candidates(dict(req,text='温度分辨率：1℃'),pages[0],all_pages=pages)
 assert not source_fact_match_candidates(dict(req,text='温度范围：40-230℃，且具有报警功能'),pages[0],all_pages=pages)


def test_not_covered_interval_has_real_negative_and_keeps_actual_value(modelcase):
 c,req,pages,row,freeze=modelcase;badreq=dict(req,text='温度范围至少覆盖：39-230℃');actual=judge_one(badreq,pages,[])
 assert actual['verdict']=='负偏离'and actual['offered_text']=='干燥温度范围：40-230℃，温度调节增量：1℃'
 assert actual['verified_source_claim']['comparison']['within_requested_bounds']is False

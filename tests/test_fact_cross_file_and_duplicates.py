"""Same device across original files and overlapping local fact packs."""
from pathlib import Path
from copy import deepcopy
import sys,json
import pytest,pymupdf
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tests'),str(R/'tools'),str(R/'.deps')]
from test_source_fact_match_freeze import modelcase,localcase,save,sha
from reviewed_source_facts import attach_reviewed_source_facts
from judge_deviations import load_corpus,judge_one
from source_fact_matching import source_fact_match_candidates
from bid_pipeline import freeze_model

@pytest.mark.parametrize('text',['型号：MODEL-A\n本机无法提供干燥温度范围','型号：MODEL-A\n干燥温度范围：50-230℃，温度调节增量：1℃'])
def test_cross_file_same_device_scope_or_value_conflict_is_not_positive_and_cannot_freeze_as_one(modelcase,text):
 c,req,pages,original,freeze=modelcase;root=c['root'];work=root/'work';source=root/'competing.pdf'
 with pymupdf.open()as doc:
  p=doc.new_page();p.insert_text((20,40),text,fontname='china-s',fontsize=8);doc.save(source)
 save(work/'att_corpus/eq91_competing.json',{'seq':91,'file':source.name,'source_file':source.name,'path':str(source),'source_sha256':sha(source),'kind':'confirm',
  'page_texts':[{'page':1,'text':text,'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
 spec=c['config']();ps=load_corpus(work/'att_corpus',source_fact_packs=spec)[91]
 assert not [q for p in ps for q in source_fact_match_candidates(req,p,all_pages=ps)]
 row=judge_one(req,ps,[]);assert row['verdict']not in {'无偏离','正偏离','响应'}
 assert freeze(row)['clauses'][0]['effective']['verdict']not in {'无偏离','正偏离','响应'}
 forged=deepcopy(original);forged.pop('verified_source_claim',None)
 for e in forged['evidence']+forged['offered_components']:e.pop('verified_source_claim',None)
 with pytest.raises(ValueError):freeze(forged)


def test_duplicate_fact_IDs_in_separate_explicit_packs_cannot_silently_select_first(localcase):
 c=localcase;one=c['config']();two=deepcopy(one[0]);fp=c['root']/'facts-copy.json';rp=c['root']/'review-copy.json'
 fp.write_bytes(c['facts_path'].read_bytes());rp.write_bytes(c['review_path'].read_bytes());two.update(facts_path=str(fp),review_path=str(rp))
 with pytest.raises(ValueError):attach_reviewed_source_facts(c['root'],{91:[c['page']]},one+[two])

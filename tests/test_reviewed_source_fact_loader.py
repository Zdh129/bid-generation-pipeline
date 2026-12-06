"""Synthetic local config/review fixtures; no real pack approval is issued."""
from pathlib import Path
from copy import deepcopy
import hashlib,json,sys
import pytest,pymupdf
ROOT=Path(__file__).resolve().parents[1];STAGE=Path(__file__).parent
sys.path[:0]=[str(STAGE),str(ROOT/'tools'),str(ROOT/'.deps')]
from source_claims import attest_source_page
from reviewed_source_facts import attach_reviewed_source_facts as attach,reviewed_fact_receipts,LocalReviewedSourceFactReceipt
KEY='_locally_reviewed_source_facts'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def tsha(s):return hashlib.sha256(s.encode()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2))

@pytest.fixture
def localcase(tmp_path):
 text='技术参数确认函\n投标型号：MODEL-A\n3、干燥温度范围：40-230℃，温度调节增量：1℃\n4、重复性（sd）2g样品：0.05%；'
 source=tmp_path/'source.pdf'
 with pymupdf.open()as doc:
  page=doc.new_page();page.insert_text((20,40),text,fontname='china-s',fontsize=8);doc.save(source)
 source_sha=sha(source);identity={'file':source.name,'page':1,'kind':'confirm','source_file':source.name,'source_path':str(source),'source_sha256':source_sha}
 page=attest_source_page({**identity,'device_seq':91,'text':text,'verification_status':'auto_passed','needs_review':False,'source':'fixture'})
 def part(a,b,role):return {'role':role,'span':[a,b],'raw_text':text[a:b],'text_sha256':tsha(text[a:b])}
 a=text.index('干燥温度范围');b=text.index('\n4、');line_start=text.rfind('\n',0,a)+1;after=b+1
 modelstart=text.index('投标型号');modelend=text.index('\n3、')
 docid=source_sha+':p1';role='drying_temperature_closed_range';fid=f'source:{source_sha}:p1:{a}-{b}:{role}'
 meta={'source_document_id':docid,'source_identity':identity,'inventory_device_seq':91,'page_text_sha256':tsha(text),'complete_reviewed_page_text':text,
  'source_model_binding':{'literal_source_label':part(modelstart,modelend,'source_model')},'other_physical_page_source_contexts':[]}
 fact={'fact_id':fid,'source_document_id':docid,'source_identity':identity,'page_text_sha256':tsha(text),'property_role':role,
  'object':{'source_object_literal':'干燥温度'},'property_label_literal':'干燥温度范围',
  'value':{'source_relation':'declared_closed_interval','lower_literal':'40','upper_literal':'230','unit_literal':'℃','source_separator_literal':'-'},
  'source_field':part(a,b,'field'),'source_atoms':[part(start,start+len(value),role)for role,value,start in [('original_lower_endpoint','40',text.index('40-230')),('original_upper_endpoint','230',text.index('230℃')),('original_interval_unit','℃',text.index('230℃')+3),('independent_adjustment_increment','1',text.index('增量：1')+3),('original_increment_unit','℃',text.index('增量：1')+4)]],'explicit_conditions':[],'parent_context':part(0,line_start,'parent'),
  'following_context':part(after,len(text),'next')}
 data={'schema':'draft_local_source_facts_v1','status':'candidate_only_not_trusted_configuration','source_documents':[meta],'facts':[fact]}
 fp=tmp_path/'facts.json';rp=tmp_path/'review.json'
 def config(data=data):
  save(fp,data);review={'schema':'independent_source_fact_review_v1','status':'source_only_passed','facts_sha256':sha(fp),'reviewed_fact_ids':[fid],
   'human_review_claimed':False,'review_fixture_not_real_source_approval':True,
   'source_documents':[{'source_document_id':docid,'source_sha256':source_sha,'page':1,'page_text_sha256':tsha(text)}]};save(rp,review)
  return [{'facts_path':str(fp),'facts_sha256':sha(fp),'review_path':str(rp),'review_sha256':sha(rp)}]
 return {'root':tmp_path,'page':page,'data':data,'config':config,'facts_path':fp,'review_path':rp,'source':source}


def test_explicit_local_review_and_current_original_issue_source_fact_only_receipt(localcase):
 c=localcase;spec=c['config']();pages=attach(c['root'],{91:[c['page']]},spec)[91];rs=reviewed_fact_receipts(pages[0],all_pages=pages)
 assert len(rs)==1 and isinstance(rs[0],LocalReviewedSourceFactReceipt)
 p=rs[0].metadata();assert p['parsed_source']['upper_literal']=='230'and p['parsed_source']['independent_increment_literal']=='1'
 assert p['source_fact_only_no_bid_semantic_approval']is True and 'verdict'not in p


def test_plain_candidate_file_or_approval_dict_has_no_runtime_authority(localcase):
 c=localcase
 assert not reviewed_fact_receipts(attach(c['root'],{91:[dict(c['page'],**{KEY:['approved']})]})[91][0],all_pages=[c['page']])
 with pytest.raises(ValueError):attach(c['root'],{91:[c['page']]},{'approved':True})
 with pytest.raises(TypeError):LocalReviewedSourceFactReceipt('{"approved":true}')

@pytest.mark.parametrize('which',['facts_hash','review_hash','review_pack','review_ids','review_source','data_value','field_span_bool','source_object','data_answer','source_bytes','stale_page'])
def test_config_review_and_source_bindings_cannot_be_forged(localcase,which):
 c=localcase;data=deepcopy(c['data']);spec=c['config'](data);page=c['page']
 if which=='facts_hash':spec[0]['facts_sha256']='f'*64
 elif which=='review_hash':spec[0]['review_sha256']='f'*64
 elif which.startswith('review_'):
  r=json.loads(c['review_path'].read_text())
  if which=='review_pack':r['facts_sha256']='f'*64
  elif which=='review_ids':r['reviewed_fact_ids']=[]
  elif which=='review_source':r['source_documents'][0]['page']=2
  save(c['review_path'],r);spec[0]['review_sha256']=sha(c['review_path'])
 elif which in {'data_value','field_span_bool','source_object','data_answer'}:
  if which=='data_value':data['facts'][0]['value']['upper_literal']='240'
  elif which=='field_span_bool':data['facts'][0]['source_field']['span'][0]=False
  elif which=='source_object':data['facts'][0]['object']['source_object_literal']='环境温度'
  elif which=='data_answer':data['facts'][0]['verdict']='无偏离'
  spec=c['config'](data)
 elif which=='source_bytes':c['source'].write_bytes(c['source'].read_bytes()+b'changed')
 elif which=='stale_page':page={**page,'text':page['text']+'\n本页仅供参考'}
 with pytest.raises((ValueError,OSError)):attach(c['root'],{91:[page]},spec)


def test_serialized_or_stale_capability_and_hidden_current_context_are_inert(localcase):
 c=localcase;spec=c['config']();pages=attach(c['root'],{91:[c['page']]},spec)[91];p=pages[0]
 assert not reviewed_fact_receipts(p,all_pages=[])
 assert not reviewed_fact_receipts(p)
 assert not reviewed_fact_receipts({**p,KEY:[str(p[KEY][0])]},all_pages=pages)
 c['facts_path'].write_text(c['facts_path'].read_text()+' ')
 assert not reviewed_fact_receipts(p,all_pages=pages)


@pytest.mark.parametrize('span',[[-1,0],[4,3],[100000,100000],[True,1]])
def test_empty_raw_slice_cannot_make_an_invalid_span_valid(span):
 from reviewed_source_facts import _part
 with pytest.raises(ValueError):_part({'span':span,'raw_text':'','text_sha256':tsha('')},'abc')

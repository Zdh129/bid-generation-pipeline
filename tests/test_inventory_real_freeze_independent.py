"""Independent inventory default-judge/freeze: quantity, whole AND, raster roles."""
from pathlib import Path
from copy import deepcopy
import os,sys,json,hashlib
import pymupdf,pytest
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tools'),str(R/'tests'),str(R/'.deps')]
from test_inventory_source_authority import pdf_bundle,raster_bundle,pdf_with_scope,write,sha
from test_inventory_default_freeze import make_case
from judge_deviations import judge_one,load_corpus
from bid_pipeline import freeze_model
from inventory_fact_matching import inventory_match_candidates,inventory_match_receipt

def raster_case(bundle,request):
 pages,spec,pack,review=bundle;root=pack.parent;work=root/'work';work.mkdir(exist_ok=True);(work/'att_corpus').mkdir(exist_ok=True);(work/'r9').mkdir(exist_ok=True);source=Path(pages[0]['source_path']);official=root/'official.pdf'
 with pymupdf.open()as pdf:
  p=pdf.new_page();p.insert_text((30,40),request,fontname='china-s');pdf.save(official)
 sources=[{'file':official.name,'page':1,'source_sha256':sha(official)}];param={'id':'raster-config','device_seq':7,'device':'测试设备','param_n':1,'index':1,'text':request,'star':False,'needs_review':False,'sources':sources}
 write(work/'att_corpus/eq7_brochure.json',{'seq':7,'file':source.name,'path':str(source),'source_file':pages[0]['source_file'],'source_sha256':sha(source),'kind':'brochure','page_texts':[{'page':1,'text':pages[0]['text'],'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
 write(work/'requirements.json',{'devices':[{'seq':7,'name':'测试设备'}],'tech_params':[param],'star_clauses':[],'counts':{'tech_params':1}});write(work/'devices.json',[{'seq':7,'name':'测试设备','params':[{'n':1,'index':1,'text':request,'star':False,'sources':sources}]}]);write(work/'r9/brand_model_r9.json',{'7':{'brand':'source','model':'QA-72'}})
 project={'deviation_policy':{'positive_as_no_deviation':True},'inventory_source_fact_packs':[spec]};loaded=load_corpus(work/'att_corpus',inventory_source_fact_packs=[spec])[7];row=judge_one(param,loaded,[])
 def freeze(j=row):
  write(work/'deviation_judgements.json',{'judgements':[j]});return freeze_model(root,work,{'package_root':str(root),'attachments_dir':str(root)},project,input_fingerprint='7'*64)
 return param,loaded,row,freeze

def test_raster_material_groups_are_source_bound_real_frozen_and_not_a_summed_inventory(raster_bundle):
 req,pages,j,freeze=raster_case(raster_bundle,'石英比色皿2只（规格：1cm）');assert j['verdict']=='无偏离'
 p=j['verified_source_claim'];assert p['protocol']=='reviewed_inventory_membership_v1'and p['source_authority_family']=='reviewed_raster'
 assert p['source_span_basis']=='reviewed_raster_page_transcription_text'and p['raster_page1_is_single_image_convention_not_native_PDF']is True
 assert p['claimed_body']=='1cm石英比色皿2只；1cm玻璃比色皿4只'and p['public_body_is_contiguous_source_quote']is False
 assert [x['graph']['count']for x in p['public_member_parts']]==['2','4']
 actual=freeze()['clauses'][0]['effective'];assert actual['offered_text']==j['offered_text']and actual['verified_source_claim']==p

@pytest.mark.parametrize('requirement_text',['比色皿2个（规格：1cm）','比色皿6个（规格：1cm）','主机1台及硅油'])
def test_no_group_selection_total_or_unknown_count_partial_AND_at_default_judge_and_freeze(pdf_bundle,raster_bundle,requirement_text):
 req,pages,j,freeze=(make_case(pdf_bundle,requirement_text)if '主机'in requirement_text else raster_case(raster_bundle,requirement_text))
 assert j['verdict']not in {'无偏离','正偏离','响应'}
 assert freeze()['clauses'][0]['effective']['verdict']not in {'无偏离','正偏离','响应'}
 fake=deepcopy(j);fake.update(verdict='无偏离',offered_text=requirement_text,source_conflict=False,needs_project_confirmation=False)
 fake.pop('verified_source_claim',None)
 for e in fake.get('evidence',[])+fake.get('offered_components',[]):e.pop('verified_source_claim',None)
 with pytest.raises(ValueError):freeze(fake)

def test_native_noncontiguous_members_keep_reference_10NTU_and_all_parent_siblings(pdf_bundle):
 req,pages,j,freeze=make_case(pdf_bundle,'配套的一级验证标准液及硅油');p=j['verified_source_claim'];assert j['verdict']=='无偏离'
 assert j['offered_text']=='10NTU 的一级验证标准液；硅油'and '装在密封小瓶中的StablCal'in p['raw_quote']and'4 节碱性电池'in p['raw_quote']
 assert '10NTU\n的一级验证标准液' in p['raw_quote']
 assert p['public_display_rule']['version']=='source_member_internal_linebreaks_to_space_v1'
 edit=p['public_display_rule']['changes'][0];a,b=edit['source_span']
 assert pages[1]['text'][a:b]==edit['source_raw']=='\n' and edit['public_replacement']==' '
 assert p['source_only_review_not_semantic_or_supply_approval']is True and p['public_body_is_contiguous_source_quote']is False
 assert '4.2 可选配置'in p['following_boundary']['raw_text']and 'USB+电源模块'not in j['offered_text']
 assert freeze()['clauses'][0]['effective']['offered_text']==j['offered_text']

@pytest.mark.parametrize('change',['raster_native_lie','group_total','material','drop_parent_item','drop_selected_part','wrong_reference','bool_comparison','missing_all','wrong_page_type'])
def test_raster_allmounted_provider_forgery_not_an_approved_source_capability(raster_bundle,change):
 req,pages,j,freeze=raster_case(raster_bundle,'石英比色皿2只（规格：1cm）');j=deepcopy(j);p=deepcopy(j['verified_source_claim'])
 if change=='raster_native_lie':p['source_span_basis']='physical_source_page_text';p['source_authority_family']='native_pdf'
 elif change=='group_total':p['local_inventory_group']['group']['items'][1]['graph']['count']='6'
 elif change=='material':p['public_member_parts'][0]['graph']['material']='玻璃'
 elif change=='drop_parent_item':p['local_inventory_group']['group']['items'].pop()
 elif change=='drop_selected_part':p['public_member_parts'].pop()
 elif change=='wrong_reference':p['local_inventory_group']['approved_pack']['review_sha256']='f'*64
 elif change=='bool_comparison':p['comparison']['within_requested_bounds']=1
 elif change=='wrong_page_type':p['page']=True
 j['verified_source_claim']=deepcopy(p)
 for e in j['evidence']+j['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if change=='missing_all':
  j.pop('verified_source_claim')
  for e in j['evidence']+j['offered_components']:e.pop('verified_source_claim',None)
 with pytest.raises(ValueError):freeze(j)

@pytest.mark.parametrize('other',['碱性电池未包含在本项目配置中','碱性电池，仅用于演示','4.2 可选配置：\n碱性电池\n4.3 耗材：\n硅油'])
def test_object_scoped_other_source_restriction_is_not_ignored_by_local_approved_pack(pdf_bundle,other):
 req,pages,j,freeze=make_case(pdf_bundle,'配套碱性电池',[other]);assert j['verdict']not in {'无偏离','正偏离','响应'}
 assert freeze()['clauses'][0]['effective']['verdict']not in {'无偏离','正偏离','响应'}

def test_unrelated_Bluetooth_optional_does_not_change_explicit_battery_membership(pdf_bundle):
 req,pages,j,freeze=make_case(pdf_bundle,'配套碱性电池',['蓝牙选件仅供选配，碱性电池4节']);assert j['verdict']=='无偏离'
 assert freeze()['clauses'][0]['effective']['offered_text']=='4 节碱性电池'

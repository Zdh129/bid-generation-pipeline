"""Staged native grid, full property set, and actual freeze boundary tests."""
from copy import deepcopy
from pathlib import Path
import hashlib,json
import pytest
import pymupdf
from source_claims import attest_source_page
from source_native_package_property import (native_package_property_candidates as candidates,
    native_package_property_receipt as receipt,replay_native_package_property as replay,
    LocalSourceNativePackagePropertyReceipt)
import judge_deviations,bid_pipeline

REQUEST='内置色标：Pt-Co/Hazen/APHA，Gardner，Iodine，CIE 值，光谱数据'
MODEL='MODEL-A/1'
PROPERTY='内置色标：Pt-Co/Hazen/APHA铂钴，Gardner加德纳，Iodine碘，CIE值，光谱数据'

@pytest.fixture
def native_package(tmp_path):
 counter=0
 def build(*,prop=PROPERTY,native_prop=None,model1=MODEL,model2=MODEL,pkgmodel=None,
           parent1='',parent2='',qty='1',trusted=True,grid=True,head=None,kind='confirm'):
  nonlocal counter
  counter+=1;path=tmp_path/f'package-{counter}.pdf'
  model=pkgmodel or model2
  p1=parent1+'技术参数确认函\n设备名称：全自动色度仪\n投标型号：'+model1
  description=model+'全自动色度仪；'+prop
  native_description=model+'全自动色度仪\n'+(prop if native_prop is None else native_prop)
  head=head or ['订货号','品名和描述','数量']
  rows=[head,['1371951',native_description,qty],['配置：','主机','1'],['','外部电源','1'],['','电源线','工']]
  title='5、'+model2+'配置：'
  p2=parent2+title+'\n'+'\t'.join(head)+'\n'+'1371951\t'+description+'\t'+qty+'\n配置：\n主机\t1\n外部电源\t1\n电源线\t工'
  with pymupdf.open() as doc:
   pg=doc.new_page(width=640,height=840);pg.insert_text((30,40),p1,fontname='china-s',fontsize=9)
   pg=doc.new_page(width=640,height=840);pg.insert_text((30,30),parent2+title,fontname='china-s',fontsize=9)
   ys=[80,105,188,214,240,266];xs=[30,120,565,615]
   if grid:
    for y in ys:pg.draw_line((xs[0],y),(xs[-1],y))
    for x in xs:pg.draw_line((x,ys[0]),(x,ys[-1]))
   for i,row in enumerate(rows):
    for col,text in enumerate(row):
     rect=pymupdf.Rect(xs[col]+4,ys[i]+3,xs[col+1]-4,ys[i+1]-2)
     assert pg.insert_textbox(rect,text,fontname='china-s',fontsize=8)>=0
   doc.save(path)
  sha=hashlib.sha256(path.read_bytes()).hexdigest()
  pages=[]
  for n,text in enumerate((p1,p2),1):
   p={'file':path.name,'source_file':'device91/'+path.name,'source_path':str(path),'source_sha256':sha,
       'page':n,'kind':kind,'device_seq':91,'text':text,'source':'recognition_import',
       'verification_status':'auto_passed','needs_review':False}
   pages.append(attest_source_page(p) if trusted else dict(p,approved=True))
  return pages
 return build

def param(req=REQUEST):
 return {'id':'local-package-property','device_seq':91,'device':'自动色度仪','param_n':1,'index':1,'text':req,'star':False,'needs_review':False}

def test_native_property_all5_and_separate_count(native_package):
 pages=native_package();cs=candidates(REQUEST,pages);assert len(cs)==1
 c=cs[0];p=receipt(c)
 assert p['protocol']=='source_native_package_property_v1'
 assert p['property_graph']['operator']=='AND' and len(p['property_graph']['members'])==5
 assert c['text']=='内置色标：Pt-Co/Hazen/APHA，Gardner，Iodine，CIE值，光谱数据'
 assert p['package_quantity_metadata']['source_raw']=='1' and p['package_quantity_metadata']['source_count']==1
 assert p['package_quantity_metadata']['source_classifier'] is None
 assert p['package_quantity_metadata']['quantity_native_cell']['column_index']==2
 assert p['following_boundary']['text']=='配置：' and '配置' not in c['text']
 assert pages[1]['text'][slice(*p['source_span'])]==p['raw_quote']
 assert p['raw_quote'].endswith('\t1') and p['property_raw_quote']==PROPERTY
 for m in p['property_graph']['members']:
  assert pages[1]['text'][slice(*m['physical_source_span'])]==m['source_member_raw']
 assert replay(REQUEST,pages,p,c['text'])
 assert '工' in p['native_table']['rows'][-1]['cells'][2]['text']

@pytest.mark.parametrize('bad',[PROPERTY.replace(x,'') for x in ['Pt-Co/Hazen/APHA铂钴','Gardner加德纳','Iodine碘','CIE值','光谱数据']]+[
 PROPERTY.replace('内置色标','色度方法'),PROPERTY.replace('内置色标','可选内置色标'),
 PROPERTY.replace('内置色标','不提供内置色标'),PROPERTY+'（仅适用指定样品）',PROPERTY+'，另一功能',PROPERTY+'，1'])
def test_full_source_predicate_and_each_member_without_extra_limits(native_package,bad):
 pages=native_package(prop=bad)
 assert candidates(REQUEST,pages)==[]
 assert judge_deviations.judge_one(param(),pages,[])['verdict']=='无证据待确认'

@pytest.mark.parametrize('parent',['可选配置：\n','以下均不供货：\n','招标参数：\n','要求值：\n','典型数据：\n','示例参数：\n','样例数据：\n','样品条件：指定粉末\n','测试条件：实验室\n'])
def test_full_parent_scope_both_physical_pages(native_package,parent):
 for key in ('parent1','parent2'):
  pages=native_package(**{key:parent});assert candidates(REQUEST,pages)==[]
  assert judge_deviations.judge_one(param(),pages,[])['verdict']=='无证据待确认'

@pytest.mark.parametrize('kwargs',[{'model1':'OTHER'},{'model2':'OTHER'},
 {'pkgmodel':MODEL+'2'},{'pkgmodel':MODEL+'-X'},{'pkgmodel':MODEL+'/2'},
 {'head':['订货号','要求值','数量']},{'head':['数量','品名和描述','订货号']},
 {'kind':'brochure'},{'grid':False},{'trusted':False},{'qty':'工'},{'qty':'1.0'},
 {'native_prop':PROPERTY.replace('内置色标','色度方法')}])
def test_native_grid_and_model_identity_cannot_be_flags(native_package,kwargs):
 assert not candidates(REQUEST,native_package(**kwargs))

@pytest.mark.parametrize('req',[REQUEST+'，且具有远程报警功能',REQUEST+'；另含紫外色标',
 REQUEST.replace('Iodine','Iodine其他型号'),REQUEST.replace('内置色标','支持色度方法'),
 REQUEST.replace('CIE 值','CIE 值，CIE 值')])
def test_whole_request_no_added_condition_or_duplicate(native_package,req):
 assert not candidates(req,native_package())

@pytest.mark.parametrize('change',[{'source_column':'required'},{'offered_column':True},
 {'_verified_offered_column_receipt':{}},{'page':True},{'device_seq':92},{'kind':'other'},
 {'source_file':'other.pdf'},{'verification_status':'unverified'},{'needs_review':True}])
def test_local_page_and_roles_cannot_be_json_overrides(native_package,change):
 pages=native_package();p=receipt(candidates(REQUEST,pages)[0]);body=p['claimed_body']
 pages[1].update(change)
 assert not candidates(REQUEST,pages) and not replay(REQUEST,pages,p,body)


def test_plain_json_receipt_and_changed_actual_source_failclosed(native_package):
 pages=native_package();c=candidates(REQUEST,pages)[0];p=receipt(c)
 with pytest.raises(TypeError):LocalSourceNativePackagePropertyReceipt(json.dumps(p))
 assert receipt(dict(c,_verified_native_package_property_receipt=str(c['_verified_native_package_property_receipt']))) is None
 assert receipt(dict(c,text=REQUEST+'全供货')) is None
 assert not candidates(REQUEST,json.loads(json.dumps(pages)))
 assert not candidates(dict(param(),device_seq=92),pages)
 path=Path(pages[0]['source_path']);path.write_bytes(path.read_bytes()+b'\nsource bytes changed')
 assert receipt(c) is None and not replay(REQUEST,pages,p,c['text'])


def save(path,obj):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(obj,ensure_ascii=False))

@pytest.fixture
def package_freeze(native_package,tmp_path):
 pages=native_package();source=Path(pages[0]['source_path']);sha=pages[0]['source_sha256']
 root=tmp_path/'freeze';work=root/'work';package=root/'package';package.mkdir(parents=True)
 official=package/'official.pdf';official.write_bytes(source.read_bytes())
 sources=[{'file':'official.pdf','page':1,'source_sha256':sha}]
 p=dict(param(),sources=sources)
 save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':source.name,'path':str(source),'source_file':pages[0]['source_file'],
    'source_sha256':sha,'kind':'confirm','page_texts':[{k:v[k] for k in ('page','text','source','verification_status','needs_review')} for v in pages]})
 save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':MODEL}})
 save(work/'requirements.json',{'devices':[{'seq':91,'name':'自动色度仪'}],'tech_params':[p],'star_clauses':[],'counts':{'tech_params':1}})
 save(work/'devices.json',[{'seq':91,'name':'自动色度仪','params':[{'n':1,'index':1,'text':REQUEST,'star':False,'sources':sources}]}])
 row=judge_deviations.judge_one(p,judge_deviations.load_corpus(work/'att_corpus')[91],[])
 def freeze(row):
  save(work/'deviation_judgements.json',{'judgements':[row]})
  return bid_pipeline.freeze_model(root,work,{'package_root':str(package),'attachments_dir':str(package)},
       {'deviation_policy':{'positive_as_no_deviation':True}},input_fingerprint='b'*64)
 return row,freeze,source


def test_actual_freeze_rebuilds_local_native_property_not_api_flags(package_freeze):
 row,freeze,_=package_freeze
 assert row['verdict']=='无偏离' and row['verified_source_claim']['protocol']=='source_native_package_property_v1'
 assert row['offered_text'].startswith('内置色标：') and not row['offered_text'].endswith('配置：')
 row['source_claim_replay']={'approved':True}
 effective=freeze(row)['clauses'][0]['effective']
 assert effective['offered_text']==row['offered_text']
 assert effective['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
 assert 'complete_built_in_property_AND_graph' in effective['source_claim_replay']['checks']

@pytest.mark.parametrize('part',['member','alias','rawspan','qty','qty_bool','bbox','header','model','parent','next',
 'metadata','body','missing_top','protocol','pending','conflict','evidence_page','component_kind','source_file'])
def test_real_freeze_allmount_fake_source_graph_or_body_rejected(package_freeze,part):
 row,freeze,_=package_freeze;row=deepcopy(row);p=deepcopy(row['verified_source_claim'])
 if part=='member':p['property_graph']['members'].pop()
 elif part=='alias':p['property_graph']['members'][0]['source_alias_raw']=None
 elif part=='rawspan':p['property_graph']['members'][0]['physical_source_span'][0]+=1
 elif part=='qty':p['package_quantity_metadata']['source_raw']='2'
 elif part=='qty_bool':p['package_quantity_metadata']['source_count']=True
 elif part=='bbox':p['package_row']['cells'][1]['bbox_pt'][0]+=1
 elif part=='header':p['native_table']['description_column_index']=2
 elif part=='model':p['model_binding']['source_model']='OTHER'
 elif part=='parent':p['parent_context']['text']='示例参数：'
 elif part=='next':p['following_boundary']['text']='选配'
 elif part=='metadata':p['no_quantity_entailment_or_supply_commitment_from_this_property_rule']=False
 elif part=='body':p['claimed_body']='内置色标：Pt-Co/Hazen/APHA，Gardner，Iodine，CIE值'
 elif part=='protocol':p['protocol']='source_table_configuration_v1'
 row['verified_source_claim']=deepcopy(p)
 for e in row['evidence']+row['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(p)
 if part=='missing_top':row.pop('verified_source_claim')
 elif part=='pending':row['verdict']='无证据待确认'
 elif part=='conflict':row['source_conflict']=True
 elif part=='evidence_page':row['evidence'][0]['page']=1
 elif part=='component_kind':row['offered_components'][0]['kind']='other'
 elif part=='source_file':row['evidence'][0]['source_file']='OTHER'
 elif part=='body':row['offered_text']=p['claimed_body']
 with pytest.raises(ValueError):freeze(row)


def test_real_freeze_reopens_actual_original_bytes(package_freeze):
 row,freeze,source=package_freeze;source.write_bytes(source.read_bytes()+b'\nsource changed')
 with pytest.raises(ValueError):freeze(row)

"""Fictional sources exercise authority boundaries; no project answers embedded."""
from copy import deepcopy
from pathlib import Path
import hashlib, json, sys
import pytest

HERE=Path(__file__).resolve().parent;ROOT=HERE.parent;BASE=ROOT.parent
sys.path[:0]=[str(HERE),str(ROOT/'tools'),str(ROOT/'.deps')]
from source_claims import attest_source_page, _page_receipt
from inventory_request_types import parse_inventory_request, parse_source_item, compare_inventory
from inventory_source_facts import (attach_inventory_source_facts, reviewed_inventory_groups,
    inventory_dependency_paths, LocalReviewedPDFInventoryReceipt, LocalReviewedRasterSourceReceipt)
from inventory_fact_matching import inventory_match_candidates, inventory_match_receipt, replay_inventory_match

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def txtsha(s): return hashlib.sha256(s.encode()).hexdigest()
def write(p, data): p.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n')
def quote(text, raw):
    a=text.index(raw);return {'span':[a,a+len(raw)],'raw_quote':raw,'text_sha256':txtsha(raw)}

def repin(bundle, data=None):
    pages,spec,pack,review=bundle
    if data is not None: write(pack,data)
    v=json.loads(review.read_text());v['facts_sha256']=sha(pack);write(review,v)
    return pages,{**spec,'facts_sha256':sha(pack),'review_sha256':sha(review)},pack,review

def pdf_with_scope(bundle, ancestor='', footer=''):
    """Fresh fictional source/review, including a real added ancestor/footer."""
    import pymupdf
    pages,spec,pack,review=bundle;source=Path(pages[0]['source_path']);oldsha=sha(source)
    values=[pages[0]['text'],ancestor+pages[1]['text']+footer]
    d=pymupdf.open()
    for text in values:
        p=d.new_page();p.insert_text((30,35),text,fontsize=9,fontname='china-s')
    source.write_bytes(d.tobytes());d.close()
    with pymupdf.open(source)as d:texts=[p.get_text()for p in d]
    newsha=sha(source);data=json.loads(pack.read_text().replace(oldsha,newsha));v=json.loads(review.read_text().replace(oldsha,newsha))
    shift=len(ancestor)
    for fact in data['facts']:
        for key in ['source_field','complete_parent_configuration']:
            fact[key]['span']=[x+shift for x in fact[key]['span']]
        q=fact['source_field'];fact['fact_id']=f"source:{newsha}:p2:{q['span'][0]}-{q['span'][1]}:basic_configuration_member"
        start=fact['complete_parent_configuration']['span'][1]+1
        fact['following_optional_and_consumable_context']={'span':[start,len(texts[1])],
            'raw_quote':texts[1][start:],'text_sha256':txtsha(texts[1][start:])}
    data['source_document_contexts']=[{'physical_page':n+1,'complete_text':t,'text_sha256':txtsha(t)}for n,t in enumerate(texts)]
    v['source_documents']=[{'source_sha256':newsha,'page':n+1,'page_text_sha256':txtsha(t),'native_text_sha256':txtsha(t)}for n,t in enumerate(texts)]
    v['reviewed_fact_ids']=[f['fact_id']for f in data['facts']]
    write(pack,data);v['facts_sha256']=sha(pack);write(review,v)
    fresh=[attest_source_page({**p,'source_sha256':newsha,'text':texts[n]})for n,p in enumerate(pages)]
    return fresh,{**spec,'facts_sha256':sha(pack),'review_sha256':sha(review)},pack,review

@pytest.fixture
def pdf_bundle(tmp_path):
    import pymupdf
    source=tmp_path/'fictional.pdf';d=pymupdf.open()
    rawpages=['仪器技术参数确认函\n投标型号：QA12\n',
        '4、配置要求：\n4.1 基本配置：\nQA12 便携式浊度仪主机，6 个样品池、装在密封小瓶中的StablCal 一级标准液、10NTU\n的一级验证标准液、硅油、4 节碱性电池、用户手册\n4.2 可选配置：\nUSB+电源模块\n4.3 耗材：\n硅油\n']
    for text in rawpages:
        p=d.new_page();p.insert_text((30,35),text,fontsize=9,fontname='china-s')
    d.save(source);d.close()
    with pymupdf.open(source)as d: texts=[p.get_text()for p in d]
    identity={'file':source.name,'path':str(source),'source_file':source.name,
              'source_sha256':sha(source),'kind':'confirm','seq':7}
    pages=[attest_source_page({'file':source.name,'source_path':str(source),'source_file':identity['source_file'],
        'source_sha256':identity['source_sha256'],'kind':'confirm','device_seq':7,'page':n+1,
        'text':t,'verification_status':'auto_passed','needs_review':False})for n,t in enumerate(texts)]
    text=texts[1];a=text.index('4.1 基本配置：');b=text.index('\n4.2 可选配置：');parent=quote(text,text[a:b])
    entries=[('QA12 便携式浊度仪主机',{'object_literal':'便携式浊度仪主机','model_literal':'QA12','count_literal':None,'quantity_not_explicitly_printed':True}),
        ('6 个样品池',{'object_literal':'样品池','count_literal':'6','classifier_literal':'个'}),
        ('装在密封小瓶中的StablCal 一级标准液',{'object_literal':'一级标准液','source_product_literal':'StablCal','container_condition_literal':'装在密封小瓶中的','count_literal':None}),
        ('10NTU\n的一级验证标准液',{'object_literal':'一级验证标准液','reference_value_literal':'10','reference_unit_literal':'NTU','count_literal':None}),
        ('硅油',{'object_literal':'硅油','count_literal':None}),
        ('4 节碱性电池',{'object_literal':'碱性电池','count_literal':'4','classifier_literal':'节'}),
        ('用户手册',{'object_literal':'用户手册','count_literal':None})]
    facts=[]
    for raw,atoms in entries:
        q=quote(text,raw);f={'fact_id':f"source:{sha(source)}:p2:{q['span'][0]}-{q['span'][1]}:basic_configuration_member",
            'source_identity':{**identity,'physical_page':2},'source_field':q,'atoms':atoms,
            'configuration_scope_literal':'基本配置','complete_parent_configuration':parent,
            'following_optional_and_consumable_context':quote(text,text[b+1:])};facts.append(f)
    data={'schema':'source_only_native_basic_configuration_candidates_v1','source_identity':identity,'facts':facts,
        'source_document_contexts':[{'physical_page':n+1,'complete_text':t,'text_sha256':txtsha(t)}for n,t in enumerate(texts)]}
    review={'schema':'independent_source_configuration_fact_review_v1','status':'source_only_passed','semantic_approval':False,
        'reviewed_fact_ids':[f['fact_id']for f in facts],'source_documents':[{'source_sha256':sha(source),'page':n+1,
            'page_text_sha256':txtsha(t),'native_text_sha256':txtsha(t)}for n,t in enumerate(texts)]}
    pack=tmp_path/'pdf_facts.json';rp=tmp_path/'pdf_review.json';write(pack,data);review['facts_sha256']=sha(pack);write(rp,review)
    return pages,{'facts_path':str(pack),'facts_sha256':sha(pack),'review_path':str(rp),'review_sha256':sha(rp)},pack,rp

@pytest.fixture
def raster_bundle(tmp_path):
    from PIL import Image,ImageDraw
    source=tmp_path/'fictional.jpg';im=Image.new('CMYK',(200,100),(5,25,40,0));draw=ImageDraw.Draw(im)
    draw.rectangle((0,0,80,80),fill=(80,10,0,10));im.save(source,'JPEG',quality=88)
    text='QA-72\n根据用户要求可选配比色架\n标准配置\n主机1台\n1cm石英比色皿2只\n1cm玻璃比色皿4只\n虚构仪器公司'
    def part(raw):
        q=quote(text,raw);return {'source_span':q['span'],'raw_quote':raw}
    identity={'file':source.name,'source_file':'materials/'+source.name,'source_path':str(source),'source_sha256':sha(source),
        'kind':'brochure','page':1,'physical_page_basis':'original_single_raster_image','device_seq':7,
        'source_mode':'CMYK','source_size_px':[200,100],'exif_orientation':1,'page_text_sha256':txtsha(text),
        'full_reviewed_page_text':text,'source_model_statement':part('QA-72'),'source_manufacturer_statement':part('虚构仪器公司')}
    page={k:identity[k]for k in ('file','source_file','source_path','source_sha256','kind','page','device_seq')}
    page.update(text=text,verification_status='auto_passed',needs_review=False)
    previews=[]
    with Image.open(source)as original:
        for i,box in enumerate([[0,0,200,100],[10,20,80,40],[90,20,160,40]]):
            crop=original.crop(box).convert('RGB');path=tmp_path/f'crop{i}.png';crop.save(path)
            previews.append({'path':str(path),'sha256':sha(path),'pixel_sha256':hashlib.sha256(crop.tobytes()).hexdigest(),
                'size_px':list(crop.size),'mode':'RGB','source_region_px':box})
    raw='标准配置\n主机1台\n1cm石英比色皿2只\n1cm玻璃比色皿4只';a=text.index(raw);b=a+len(raw)
    section={**part(raw),'header':part('标准配置'),'all_original_items_in_transcription_order':[part(t)for t in raw.splitlines()[1:]],
        'following_context':{'span':[b,len(text)],'text':text[b:],'text_sha256':txtsha(text[b:])},'inspection_preview':previews[0]}
    optional=part('根据用户要求可选配比色架');facts=[]
    for i,(material,count)in enumerate([('石英','2'),('玻璃','4')]):
        literal='1cm'+material+'比色皿'+count+'只';q=part(literal);cursor=q['source_span'][0];atoms=[]
        for role,value in [('specification_literal','1cm'),('material',material),('object','比色皿'),('quantity_literal',count),('quantity_classifier','只')]:
            atoms.append({'role':role,'literal':value,'source_span':[cursor,cursor+len(value)]});cursor+=len(value)
        facts.append({'fact_id':f"source:{sha(source)}:p1:{q['source_span'][0]}-{q['source_span'][1]}:standard_configuration_{material}_cuvette_group",
            **q,'source_identity':{k:identity[k]for k in ('source_file','source_path','source_sha256','file','device_seq','page','kind','page_text_sha256')},
            'atoms':atoms,'source_semantics':{'object_literal':'比色皿','material_literal':material,'specification_literal':'1cm',
                'quantity_literal':count,'quantity_classifier_literal':'只'},'parent_configuration_section':section,
            'distinct_optional_feature_scope':optional,'raster_item_inspection':previews[i+1]})
    data={'schema':'source_only_raster_configuration_fact_candidates_v1','source':identity,'facts':facts,
        'source_review':{'inspection_previews':previews},'distinct_optional_feature_preserved':optional}
    review={'schema':'independent_source_configuration_fact_review_v1','status':'source_only_passed','semantic_approval':False,
        'reviewed_fact_ids':[f['fact_id']for f in facts],'source_documents':[{k:identity[k]for k in ('source_sha256','source_file','page','page_text_sha256')}]}
    pack=tmp_path/'raster_facts.json';rp=tmp_path/'raster_review.json';write(pack,data);review['facts_sha256']=sha(pack);write(rp,review)
    return [page],{'facts_path':str(pack),'facts_sha256':sha(pack),'review_path':str(rp),'review_sha256':sha(rp)},pack,rp

def loaded(bundle):
    pages,spec,_,_=bundle
    return attach_inventory_source_facts(BASE/'repo_candidate',{7:pages},[spec])[7]

def candidates(text,pages):
    return [c for p in pages for c in inventory_match_candidates({'device_seq':7,'text':text},p,all_pages=pages)]

@pytest.mark.parametrize('text',['配套一级标准液','配套的一级验证标准液及硅油','配套碱性电池'])
def test_pdf_whole_basic_membership_and_exact_replay(pdf_bundle,text):
    pages=loaded(pdf_bundle);cs=candidates(text,pages);assert len(cs)==1
    p=inventory_match_receipt(cs[0]);assert p and replay_inventory_match(text,pages,p,cs[0]['text'])
    assert '4 节碱性电池' in p['raw_quote'] and '10NTU' in p['raw_quote'] and '6 个样品池' in p['raw_quote']
    assert 'USB+电源模块' not in cs[0]['text'] and '4.2 可选配置' in p['following_boundary']['raw_text']
    expected={'配套一级标准液':'装在密封小瓶中的StablCal 一级标准液',
              '配套的一级验证标准液及硅油':'10NTU 的一级验证标准液；硅油',
              '配套碱性电池':'4 节碱性电池'}
    assert cs[0]['text']==expected[text]
    assert all(part['raw_quote']in p['raw_quote']for part in p['public_member_parts'])

@pytest.mark.parametrize('text',['主机1台','配套硅油1个','配套一级标准液1个','配备USB+电源模块','一级验证标准液及二级标准液','比色皿架1个'])
def test_unknown_count_and_optional_member_never_invented(pdf_bundle,text):
    assert not candidates(text,loaded(pdf_bundle))

def test_raster_disjoint_authority_no_group_total_or_selection(raster_bundle):
    pages=loaded(raster_bundle);groups=reviewed_inventory_groups(pages[0],all_pages=pages)
    assert len(groups)==1 and type(groups[0])is LocalReviewedRasterSourceReceipt and not _page_receipt(pages[0])
    assert [i['graph']['count']for i in groups[0].metadata()['group']['items']]==['1','2','4']
    assert not candidates('比色皿2个（规格：1cm）',pages)
    assert not candidates('比色皿6个（规格：1cm）',pages)
    assert not candidates('比色皿架1个',pages)
    assert not candidates('比色皿≥7个（规格：1cm）',pages)
    assert not candidates('比色皿≥2个（规格：10mm）',pages)

@pytest.mark.parametrize('count',[True,False,0,1,1.0,'0','-2','1.0','1-2','工'])
def test_invalid_typed_count_not_coerced(count):
    req=parse_inventory_request('配套碱性电池');source=[{'object':'碱性电池','count':count,'classifier':'节'}]
    assert compare_inventory(req,source)is None

@pytest.mark.parametrize('cls',[LocalReviewedPDFInventoryReceipt,LocalReviewedRasterSourceReceipt])
def test_serialized_or_provider_flags_not_authority(cls):
    with pytest.raises(TypeError):cls('{}')

def test_ordinary_json_copy_cannot_restore_inventory_capability(raster_bundle):
    pages=loaded(raster_bundle);plain=json.loads(json.dumps(pages));assert not reviewed_inventory_groups(plain[0],all_pages=plain)

@pytest.mark.parametrize('field',['facts_path','review_path'])
def test_current_external_bytes_required(pdf_bundle,field):
    pages=loaded(pdf_bundle);spec=pdf_bundle[1];p=Path(spec[field]);p.write_text(p.read_text()+' ')
    assert not candidates('配套碱性电池',pages)

def test_duplicate_pack_ids_rejected(pdf_bundle):
    pages,spec,_,_=pdf_bundle
    with pytest.raises(ValueError,match='duplicate'):attach_inventory_source_facts(BASE,{7:pages},[spec,spec])

@pytest.mark.parametrize('box',[[True,0,20,20],[1.0,0,20,20],[-1,0,20,20],[10,0,5,20],[0,0,999,20]])
def test_raster_invalid_native_ROI_rejected_even_if_config_repin(raster_bundle,box):
    d=json.loads(raster_bundle[2].read_text());d['source_review']['inspection_previews'][0]['source_region_px']=box
    with pytest.raises(ValueError):loaded(repin(raster_bundle,d))

@pytest.mark.parametrize('key,value',[('source_mode','RGB'),('source_size_px',[200.0,100]),('exif_orientation',True),('exif_orientation',6)])
def test_raster_decoder_identity_not_faked(raster_bundle,key,value):
    d=json.loads(raster_bundle[2].read_text());d['source'][key]=value
    with pytest.raises(ValueError):loaded(repin(raster_bundle,d))

def test_changed_raster_atom_or_dropped_sibling_rejected(raster_bundle):
    d=json.loads(raster_bundle[2].read_text());d['facts'][0]['atoms'][-2]['literal']='4'
    with pytest.raises(ValueError):loaded(repin(raster_bundle,d))

def test_removed_same_doc_context_and_forged_status_revoke_caps(pdf_bundle,raster_bundle):
    pages=loaded(pdf_bundle);assert not candidates('配套硅油',pages[1:])
    rp=loaded(raster_bundle);rp[0]['verification_status']='rejected';assert not reviewed_inventory_groups(rp[0],all_pages=rp)

def test_proof_mutations_do_not_replay(pdf_bundle):
    pages=loaded(pdf_bundle);c=candidates('配套碱性电池',pages)[0];p=inventory_match_receipt(c)
    bad=deepcopy(p);bad['claimed_body']='配套碱性电池';assert not replay_inventory_match('配套碱性电池',pages,bad,bad['claimed_body'])
    bad=deepcopy(p);bad['local_inventory_group']['group']['items'][5]['graph']['count']='1'
    assert not replay_inventory_match('配套碱性电池',pages,bad,c['text'])

@pytest.mark.parametrize('text',['碱性电池无法提供','本产品全部参数仅供参考','本节功能全部选配'])
def test_other_verified_source_withdraws_membership(pdf_bundle,text,tmp_path):
    import pymupdf
    pages=loaded(pdf_bundle);path=tmp_path/'second.pdf';d=pymupdf.open();p=d.new_page();p.insert_text((30,40),text,fontname='china-s');d.save(path);d.close()
    other=attest_source_page({**{k:pages[0][k]for k in ['kind','device_seq','verification_status','needs_review']},
        'source_path':str(path),'source_file':'materials/second.pdf','source_sha256':sha(path),'file':path.name,'page':1,'text':text})
    # Cross-file same-object denial is withdrawal. Global scope on an unrelated
    # file alone cannot retroactively scope this original's configuration.
    if '碱性电池' in text:assert not candidates('配套碱性电池',pages+[other])
    else:assert candidates('配套碱性电池',pages+[other])

def test_actual_dependencies_include_both_configs_and_all_raster_crop_bytes(raster_bundle):
    paths=inventory_dependency_paths([raster_bundle[1]],BASE)
    assert len(paths)==6 and raster_bundle[2]in paths and raster_bundle[3]in paths

@pytest.mark.parametrize('ancestor,footer',[
    ('招标要求：\n',''),('以下为选配配置：\n',''),('示例参数：\n',''),('以下配置仅限23℃条件下：\n',''),
    ('','以上所有参数仅供参考'),('','前述参数均为示例'),('','本节功能全部选配'),('','碱性电池无法提供')])
def test_complete_same_document_scope_never_erased_by_basic_header(pdf_bundle,ancestor,footer):
    pages=loaded(pdf_with_scope(pdf_bundle,ancestor,footer))
    assert reviewed_inventory_groups(pages[1],all_pages=pages)
    assert not candidates('配套碱性电池',pages)

def test_cross_file_explicit_same_group_count_conflict(pdf_bundle,tmp_path):
    import pymupdf
    pages=loaded(pdf_bundle);source=tmp_path/'different.pdf';d=pymupdf.open();p=d.new_page();p.insert_text((20,30),'碱性电池2节',fontname='china-s');d.save(source);d.close()
    other=attest_source_page({**pages[0],'source_path':str(source),'source_file':source.name,'file':source.name,
        'source_sha256':sha(source),'page':1,'text':'碱性电池2节'})
    assert not candidates('配套碱性电池',pages+[other])

def test_focused_multi_member_public_graph_preserves_complete_parent(pdf_bundle):
    pages=loaded(pdf_bundle);c=candidates('配套的一级验证标准液及硅油',pages)[0];p=inventory_match_receipt(c)
    assert c['text']=='10NTU 的一级验证标准液；硅油'
    assert len(p['public_member_parts'])==2 and p['public_body_is_contiguous_source_quote']is False
    assert len(p['local_inventory_group']['group']['items'])==7
    bad=deepcopy(p);bad['public_member_parts']=bad['public_member_parts'][:1]
    assert not replay_inventory_match('配套的一级验证标准液及硅油',pages,bad,c['text'])

@pytest.mark.parametrize('other',['碱性电池仅供选配','碱性电池需另购','碱性电池4节，需另购','4.2 可选配置：\n碱性电池',
    '碱性电池，仅用于演示','碱性电池，仅供参考','碱性电池，仅在23℃条件下提供'])
def test_same_object_optional_source_withdraws_presence(pdf_bundle,tmp_path,other):
    import pymupdf
    pages=loaded(pdf_bundle);source=tmp_path/'optional.pdf';d=pymupdf.open();p=d.new_page();p.insert_text((20,30),other,fontname='china-s');d.save(source);d.close()
    added=attest_source_page({**pages[0],'source_path':str(source),'source_file':source.name,'file':source.name,
        'source_sha256':sha(source),'page':1,'text':other})
    assert not candidates('配套碱性电池',pages+[added])

@pytest.mark.parametrize('other',['蓝牙模块选配，碱性电池4节','蓝牙模块选配；碱性电池4节','蓝牙选件仅供选配，碱性电池4节',
    '碱性电池4节，蓝牙模块仅用于演示','4.2 可选配置：\n蓝牙模块\n4.3 耗材：\n硅油'])
def test_unrelated_optional_object_not_global_mask(pdf_bundle,tmp_path,other):
    import pymupdf
    pages=loaded(pdf_bundle);source=tmp_path/'bluetooth.pdf';d=pymupdf.open();p=d.new_page();p.insert_text((20,30),other,fontname='china-s');d.save(source);d.close()
    added=attest_source_page({**pages[0],'source_path':str(source),'source_file':source.name,'file':source.name,
        'source_sha256':sha(source),'page':1,'text':other})
    assert candidates('配套碱性电池',pages+[added])

@pytest.mark.parametrize('field,value',[('page',True),('page',1.0),('device_seq',7.0),('source_column','offered'),('offered_column',False),('_projection_source_page',False)])
def test_raster_capability_rechecks_actual_types_and_whole_page_role(raster_bundle,field,value):
    pages=loaded(raster_bundle);altered={**pages[0],field:value}
    assert not reviewed_inventory_groups(altered,all_pages=pages)

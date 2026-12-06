"""Use the shared staged bridge to exercise real judge/freeze authority gates."""
from copy import deepcopy
from pathlib import Path
import hashlib, json, os, sys
import pytest

HERE=Path(__file__).resolve().parent;ROOT=HERE.parent
sys.path[:0]=[str(HERE),str(ROOT/'tools'),str(ROOT/'.deps')]
from test_inventory_source_authority import pdf_bundle,pdf_with_scope,sha,write
from judge_deviations import load_corpus, judge_one, parse_explicit_deviations
from bid_pipeline import freeze_model

def make_case(bundle,text='配套的一级验证标准液及硅油',others=()):
    import pymupdf
    rawpages,spec,pack,review=bundle;root=pack.parent;work=root/'work';work.mkdir(exist_ok=True)
    (work/'att_corpus').mkdir(exist_ok=True);(work/'r9').mkdir(exist_ok=True)
    source=Path(rawpages[0]['source_path']);official=root/'official.pdf';d=pymupdf.open();p=d.new_page();p.insert_text((25,40),text,fontname='china-s');d.save(official);d.close()
    sources=[{'file':official.name,'page':1,'source_sha256':sha(official)}]
    req={'id':'fictional-inventory-request','device_seq':7,'device':'虚构仪器','param_n':1,'index':1,'text':text,'star':False,'needs_review':False,'sources':sources}
    write(work/'att_corpus/eq7_confirm.json',{'seq':7,'file':source.name,'path':str(source),'source_file':source.name,
        'source_sha256':sha(source),'kind':'confirm','page_texts':[{'page':p['page'],'text':p['text'],
        'source':'recognition_import','verification_status':'auto_passed','needs_review':False}for p in rawpages]})
    for n,value in enumerate(others):
        other=root/f'other{n}.pdf';d=pymupdf.open();p=d.new_page();p.insert_text((25,40),value,fontname='china-s');d.save(other);d.close()
        write(work/f'att_corpus/eq7_other{n}.json',{'seq':7,'file':other.name,'path':str(other),'source_file':other.name,
            'source_sha256':sha(other),'kind':'confirm','page_texts':[{'page':1,'text':value,'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
    write(work/'requirements.json',{'devices':[{'seq':7,'name':req['device']}],'tech_params':[req],'star_clauses':[],'counts':{'tech_params':1}})
    write(work/'devices.json',[{'seq':7,'name':req['device'],'params':[{'n':1,'index':1,'text':text,'star':False,'sources':sources}]}])
    write(work/'r9/brand_model_r9.json',{'7':{'brand':'虚构测试','model':'QA12'}})
    project={'deviation_policy':{'positive_as_no_deviation':True},'inventory_source_fact_packs':[spec]}
    pages=load_corpus(work/'att_corpus',inventory_source_fact_packs=[spec])[7]
    row=judge_one(req,pages,parse_explicit_deviations(pages))
    def freeze(actual=row):
        write(work/'deviation_judgements.json',{'judgements':[actual]})
        return freeze_model(root,work,{'package_root':str(root),'attachments_dir':str(root)},project,input_fingerprint='a'*64)
    return req,pages,row,freeze

@pytest.mark.parametrize('text',['配套一级标准液','配套的一级验证标准液及硅油','配套碱性电池'])
def test_real_default_judge_and_freeze_preserve_source_members(pdf_bundle,text):
    req,pages,row,freeze=make_case(pdf_bundle,text)
    assert row['verdict']=='无偏离'
    proof=row['verified_source_claim'];assert proof['protocol']=='reviewed_inventory_membership_v1'
    assert proof['source_only_review_not_semantic_or_supply_approval']is True
    assert row['offered_source_text']==proof['raw_quote'] and row['offered_text']==proof['claimed_body']
    model=freeze();assert model['clauses'][0]['effective']['offered_text']==row['offered_text']

@pytest.mark.parametrize('change',['body','member_count','drop_sibling','drop_public_part','role','model','raw','span_bool',
    'comparison_bool','request','missing_top','all_removed','facts_bytes','review_bytes'])
def test_forged_or_stripped_inventory_proof_cannot_freeze(pdf_bundle,change):
    req,pages,row,freeze=make_case(pdf_bundle);row=deepcopy(row);proof=deepcopy(row['verified_source_claim'])
    if change=='body':row['offered_text']='配套一级验证标准液及硅油';proof['claimed_body']=row['offered_text']
    elif change=='member_count':proof['local_inventory_group']['group']['items'][5]['graph']['count']='1'
    elif change=='drop_sibling':proof['local_inventory_group']['group']['items'].pop()
    elif change=='drop_public_part':proof['public_member_parts'].pop()
    elif change=='role':proof['source_authority_family']='provider_approved'
    elif change=='model':proof['local_inventory_group']['group']['model']='OTHER'
    elif change=='raw':proof['raw_quote']='一级验证标准液'
    elif change=='span_bool':proof['source_span'][0]=True
    elif change=='comparison_bool':proof['comparison']['within_requested_bounds']=1
    elif change=='request':proof['request_graph']['items'][0]['object']='一级标准液'
    row['verified_source_claim']=deepcopy(proof)
    for record in row['evidence']+row['offered_components']:
        if record.get('verified_source_claim'):record['verified_source_claim']=deepcopy(proof)
    if change in {'missing_top','all_removed'}:row.pop('verified_source_claim')
    if change=='all_removed':
        for record in row['evidence']+row['offered_components']:record.pop('verified_source_claim',None)
    if change in {'facts_bytes','review_bytes'}:
        path=pdf_bundle[2 if change=='facts_bytes'else 3];path.write_text(path.read_text()+' ')
    with pytest.raises(ValueError):freeze(row)

@pytest.mark.parametrize('ancestor,footer',[
    ('招标要求：\n',''),('以下为选配配置：\n',''),('示例参数：\n',''),('以下配置仅限23℃条件下：\n',''),
    ('','以上所有参数仅供参考'),('','前述参数均为示例'),('','本节功能全部选配'),('','碱性电池无法提供')])
def test_same_document_scope_default_and_real_freeze_fail_closed(pdf_bundle,ancestor,footer):
    req,pages,row,freeze=make_case(pdf_with_scope(pdf_bundle,ancestor,footer),'配套碱性电池')
    assert row['verdict']not in {'无偏离','正偏离','响应'}
    assert freeze()['clauses'][0]['effective']['verdict']not in {'无偏离','正偏离','响应'}
    fake=deepcopy(row);fake.update(verdict='无偏离',needs_project_confirmation=False,source_conflict=False,offered_text='4 节碱性电池',offered_source_text='4 节碱性电池')
    fake.pop('verified_source_claim',None)
    for record in fake['evidence']+fake['offered_components']:record.pop('verified_source_claim',None)
    with pytest.raises(ValueError):freeze(fake)

@pytest.mark.parametrize('other',['碱性电池无法提供','碱性电池2节','碱性电池仅供选配','碱性电池需另购','4.2 可选配置：\n碱性电池',
    '碱性电池，仅用于演示','碱性电池，仅供参考','碱性电池，仅在23℃条件下提供'])
def test_other_file_denial_or_different_count_never_restores_old_positive(pdf_bundle,other):
    req,pages,row,freeze=make_case(pdf_bundle,'配套碱性电池',[other])
    assert row['verdict']not in {'无偏离','正偏离','响应'}
    assert freeze()['clauses'][0]['effective']['verdict']not in {'无偏离','正偏离','响应'}
    fake=deepcopy(row);fake.update(verdict='无偏离',needs_project_confirmation=False,source_conflict=False,offered_text='4 节碱性电池')
    fake.pop('verified_source_claim',None)
    for record in fake['evidence']+fake['offered_components']:record.pop('verified_source_claim',None)
    with pytest.raises(ValueError):freeze(fake)

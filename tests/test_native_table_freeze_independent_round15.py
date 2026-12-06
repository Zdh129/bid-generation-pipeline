"""Independent real freeze of native table counts, optional isolated bridge."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from judge_deviations import judge_one,load_corpus
from bid_pipeline import freeze_model
from test_native_table_configuration_independent_round15 import manufacturer,REQS


def save(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False))


@pytest.fixture
def native_case(tmp_path,manufacturer):
    pages=manufacturer();source=Path(pages[0]['source_path']);digest=hashlib.sha256(source.read_bytes()).hexdigest()
    root=tmp_path/'isolated-native';work=root/'work';package=root/'package';package.mkdir(parents=True)
    (package/'official.pdf').write_bytes(source.read_bytes());sources=[{'file':'official.pdf','page':1,'source_sha256':digest}]
    save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':source.name,'path':str(source),'source_file':pages[0]['source_file'],
        'source_sha256':digest,'kind':'confirm','page_texts':[{k:p[k]for k in ['page','text','source','verification_status','needs_review']}for p in pages]})
    save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':'MODEL-A'}})
    def build(req):
        param={'id':'independent-native','device_seq':91,'device':'测试设备','param_n':1,'index':1,
            'text':req,'star':False,'needs_review':False,'sources':sources}
        save(work/'requirements.json',{'devices':[{'seq':91,'name':'测试设备'}],'tech_params':[param],'star_clauses':[],'counts':{'tech_params':1}})
        save(work/'devices.json',[{'seq':91,'name':'测试设备','params':[{'n':1,'index':1,'text':req,'star':False,'sources':sources}]}])
        return judge_one(param,load_corpus(work/'att_corpus')[91],[])
    def freeze(row):
        save(work/'deviation_judgements.json',{'judgements':[row]})
        return freeze_model(root,work,{'package_root':str(package),'attachments_dir':str(package)},
            {'deviation_policy':{'positive_as_no_deviation':True}},input_fingerprint='c'*64)
    return build,freeze,source


@pytest.mark.parametrize('req',REQS)
def test_all_four_native_configurations_pass_real_assemble_validate_and_local_replay(native_case,req):
    build,freeze,source=native_case;row=build(req)
    assert row['verdict']=='无偏离'and row['verified_source_claim']['protocol']=='source_table_configuration_v1'
    row['source_claim_replay']={'approved':True}
    effective=freeze(row)['clauses'][0]['effective']
    assert effective['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
    assert effective['offered_text']==row['offered_text']and effective['offered_source_text']==row['verified_source_claim']['raw_quote']
    assert effective['verified_source_claim']['source_classifier']is None
    if req==REQS[3]:assert effective['offered_text'].count('常温')==2 and effective['offered_text'].count('W600/OG')==2


@pytest.mark.parametrize('change',['count','count_bool','count_float','native_bbox','native_header','model','source_unit','conditions',
    'public_body','parent','following','missing_top','missing_evidence','source_identity'])
def test_consistent_all_mount_counterfeit_cell_and_scope_proofs_cannot_freeze(native_case,change):
    build,freeze,source=native_case;row=deepcopy(build(REQS[3]));proof=deepcopy(row['verified_source_claim'])
    if change=='count':proof['inventory_AND_graph'][0]['source_count']=2
    elif change=='count_bool':proof['inventory_AND_graph'][0]['source_count']=True
    elif change=='count_float':proof['inventory_AND_graph'][0]['source_count']=1.0
    elif change=='native_bbox':proof['inventory_AND_graph'][0]['native_row']['cells'][2]['bbox_pt'][0]+=2
    elif change=='native_header':proof['native_table']['quantity_column_index']=1
    elif change=='model':proof['model_binding']['source_model']='MODEL-A2'
    elif change=='source_unit':proof['source_classifier']='个'
    elif change=='conditions':proof['claimed_body']=proof['claimed_body'].replace('常温','')
    elif change=='public_body':row['offered_text']=row['offered_text'].replace('1个','2个')
    elif change=='parent':proof['parent_context']['text']='样例数据：'
    elif change=='following':proof['following_boundary']['text']='选配功能：'
    elif change=='source_identity':proof['page']=1
    row['verified_source_claim']=deepcopy(proof)
    for e in row['evidence']+row['offered_components']:
        if e.get('verified_source_claim',{}).get('protocol')=='source_table_configuration_v1':e['verified_source_claim']=deepcopy(proof)
    if change=='conditions':row['offered_text']=proof['claimed_body']
    elif change=='missing_top':row.pop('verified_source_claim')
    elif change=='missing_evidence':
        for e in row['evidence']:e.pop('verified_source_claim',None)
    row['source_claim_replay']={'approved':True,'provider':'API'}
    with pytest.raises(ValueError):freeze(row)


def test_native_pdf_bytes_changed_after_approval_invalidates_real_freeze(native_case):
    build,freeze,source=native_case;row=build(REQS[0]);source.write_bytes(source.read_bytes()+b'\nchanged source')
    with pytest.raises(ValueError):freeze(row)

"""Real native-table model freeze through production hooks, no mocks."""
from copy import deepcopy
import hashlib,json,sys
from pathlib import Path
import pytest

import judge_deviations
import bid_pipeline
from test_source_table_configuration_round15 import native_table,REQUESTS


def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(obj,ensure_ascii=False))


@pytest.fixture
def native_freeze(native_table,tmp_path):
    pages=native_table();source=Path(pages[0]['source_path']);digest=hashlib.sha256(source.read_bytes()).hexdigest()
    root=tmp_path/'freeze-root';work=root/'work';package=root/'package';package.mkdir(parents=True)
    official=package/'official.pdf';official.write_bytes(source.read_bytes())
    sources=[{'file':'official.pdf','page':1,'source_sha256':digest}]
    save(work/'att_corpus/eq91_confirm.json',{'seq':91,'file':source.name,'path':str(source),
        'source_file':pages[0]['source_file'],'source_sha256':digest,'kind':'confirm','page_texts':[
            {k:p[k] for k in ('page','text','source','verification_status','needs_review')} for p in pages]})
    save(work/'r9/brand_model_r9.json',{'91':{'brand':'fixture','model':'PFXi-195/1'}})
    def build(req):
        p={'id':'native-table-fixture','device_seq':91,'device':'自动色度仪','param_n':1,'index':1,
           'text':req,'star':False,'needs_review':False,'sources':sources}
        save(work/'requirements.json',{'devices':[{'seq':91,'name':'自动色度仪'}],'tech_params':[p],
             'star_clauses':[],'counts':{'tech_params':1}})
        save(work/'devices.json',[{'seq':91,'name':'自动色度仪','params':[{'n':1,'index':1,'text':req,'star':False,'sources':sources}]}])
        return judge_deviations.judge_one(p,judge_deviations.load_corpus(work/'att_corpus')[91],[])
    def freeze(row):
        save(work/'deviation_judgements.json',{'judgements':[row]})
        return bid_pipeline.freeze_model(root,work,{'package_root':str(package),'attachments_dir':str(package)},
            {'deviation_policy':{'positive_as_no_deviation':True}},input_fingerprint='b'*64)
    return build,freeze,source


@pytest.mark.parametrize('req',REQUESTS)
def test_real_native_count_freeze_replays_from_original_pdf(native_freeze,req):
    build,freeze,source=native_freeze;row=build(req)
    assert row['verdict']=='无偏离' and row['verified_source_claim']['protocol']=='source_table_configuration_v1'
    row['source_claim_replay']={'approved':True}
    effective=freeze(row)['clauses'][0]['effective']
    assert effective['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
    assert effective['offered_text']==row['offered_text']
    assert effective['offered_source_text']==row['verified_source_claim']['raw_quote']


@pytest.mark.parametrize('part',['native_count','source_count','row_bbox','header','model','parent','end',
    'classifier_source','body_drops_conditions','missing_top','evidence_kind','pending','conflict'])
def test_freeze_rejects_all_mounted_counterfeit_table_proofs(native_freeze,part):
    build,freeze,source=native_freeze;row=build(REQUESTS[3]);changed=deepcopy(row)
    proof=deepcopy(row['verified_source_claim'])
    if part=='native_count':proof['inventory_AND_graph'][0]['native_row']['cells'][2]['text']='2'
    elif part=='source_count':proof['inventory_AND_graph'][0]['source_count_raw']='2'
    elif part=='row_bbox':proof['inventory_AND_graph'][0]['native_row']['cells'][2]['bbox_pt'][0]+=3
    elif part=='header':proof['native_table']['quantity_column_index']=1
    elif part=='model':proof['model_binding']['source_model']='OTHER-MODEL'
    elif part=='parent':proof['parent_context']['text']='仅供参考：'
    elif part=='end':proof['following_boundary']['text']='选配'
    elif part=='classifier_source':proof['source_classifier']='个'
    elif part=='body_drops_conditions':proof['claimed_body']='10mm比色皿及5mm比色皿各1个'
    changed['verified_source_claim']=deepcopy(proof)
    for e in changed['evidence']+changed['offered_components']:
        if e.get('verified_source_claim',{}).get('protocol')=='source_table_configuration_v1':
            e['verified_source_claim']=deepcopy(proof)
    if part=='body_drops_conditions':changed['offered_text']=proof['claimed_body']
    elif part=='missing_top':changed.pop('verified_source_claim')
    elif part=='evidence_kind':changed['evidence'][0]['kind']='other'
    elif part=='pending':changed['verdict']='无证据待确认'
    elif part=='conflict':changed['source_conflict']=True
    with pytest.raises(ValueError):freeze(changed)


def test_original_file_change_invalidates_both_page_and_table_receipts(native_freeze):
    build,freeze,source=native_freeze;row=build(REQUESTS[0])
    source.write_bytes(source.read_bytes()+b'\nchanged original')
    with pytest.raises(ValueError):freeze(row)

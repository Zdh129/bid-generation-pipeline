"""Independent real model-freeze replay of supported source display proofs."""
from copy import deepcopy
import hashlib
import json
import pymupdf
import pytest

from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze,save
from test_supported_normalization_independent_round14 import CASES
from judge_deviations import judge_one,load_corpus


def prepare(case,index=1):
    req,raw,kind=CASES[index]
    if index==4:raw='控温范围：-10~70℃\n'+raw
    source=case['supplier'];source.unlink()
    with pymupdf.open()as pdf:
        page=pdf.new_page();page.insert_text((40,50),raw,fontname='china-s',fontsize=9);pdf.save(source)
    digest=hashlib.sha256(source.read_bytes()).hexdigest();source.with_name('official.pdf').write_bytes(source.read_bytes())
    sources=[{'file':'official.pdf','page':1,'source_sha256':digest}]
    param={'id':'fixture-normalization','device_seq':91,'device':'测试设备','param_n':1,'n':1,'index':1,
        'text':req,'star':False,'sources':sources,'needs_review':False}
    save(case['work']/'requirements.json',{'devices':[{'seq':91,'name':'测试设备'}],
        'tech_params':[param],'star_clauses':[],'counts':{'tech_params':1}})
    save(case['work']/'devices.json',[{'seq':91,'name':'测试设备','params':[param]}])
    save(case['work']/'att_corpus/eq91_confirm.json',{'seq':91,'file':source.name,'path':str(source),
        'source_file':source.name,'source_sha256':digest,'kind':kind,'page_texts':[{'page':1,'text':raw,
        'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
    pages=load_corpus(case['work']/'att_corpus')[91]
    baseline=judge_one(param,pages,[],allow_response_normalization=False)
    row=judge_one(param,pages,[])
    assert baseline['verdict']in {'无偏离','正偏离'}
    assert row['verdict']==baseline['verdict']
    assert row['verified_source_claim']['protocol']=='supported_response_normalization_v1'
    case['judgement']=row
    save(case['work']/'deviation_judgements.json',{'judgements':[row]})
    return param,pages,baseline,row


@pytest.mark.parametrize('index',range(6))
def test_actual_freeze_rejudges_original_semantics_and_replays_all_six_source_proofs(freeze_case,index):
    param,pages,baseline,row=prepare(freeze_case,index)
    row=deepcopy(row);row['source_claim_replay']={'provider':'API','approved':True}
    effective=freeze(freeze_case,row)['clauses'][0]['effective']
    proof=effective['verified_source_claim']
    assert effective['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
    assert proof['semantic_approval']is False
    assert effective['offered_text'].rstrip('。；;')==param['text'].rstrip('。；;')
    assert effective['offered_source_text']==proof['raw_quote']


@pytest.mark.parametrize('change',['source_value','model','parts','parent','following','semantic_approval',
                                  'raw_body','body','missing_top','missing_evidence','requirement','page'])
def test_all_mounted_fake_normalization_proofs_or_missing_top_are_rejected(freeze_case,change):
    param,pages,baseline,row=prepare(freeze_case)
    row=deepcopy(row);proof=deepcopy(row['verified_source_claim'])
    if change=='source_value':proof['raw_quote']=proof['raw_quote'].replace('1000N','900N')
    elif change=='model':proof['source_body_before_normalization']=proof['source_body_before_normalization'].replace('HD-604-S','HD-606-S')
    elif change=='parts':proof['parts'][-1]['raw_text']=proof['parts'][-1]['raw_text'].replace('1 个','2 个')
    elif change=='parent':proof['parent_context']['text']='招标参数：'
    elif change=='following':proof['following_boundary']['text']='可选配置：'
    elif change=='semantic_approval':proof['semantic_approval']=True
    elif change=='raw_body':proof['source_body_before_normalization']='1000N力传感器1个'
    elif change=='body':row['offered_text']='1000N力传感器2个'
    elif change=='requirement':row['req_text']='1000N力传感器2个'
    elif change=='page':proof['page']=2
    row['verified_source_claim']=deepcopy(proof)
    for item in row['evidence']+row['offered_components']:
        if item.get('verified_source_claim',{}).get('protocol')=='supported_response_normalization_v1':
            item['verified_source_claim']=deepcopy(proof)
    if change=='missing_top':row.pop('verified_source_claim')
    elif change=='missing_evidence':
        for item in row['evidence']:item.pop('verified_source_claim',None)
    row['source_claim_replay']={'approved':True}
    with pytest.raises(ValueError):freeze(freeze_case,row)


def test_original_source_bytes_changed_after_approval_cannot_freeze(freeze_case):
    prepare(freeze_case)
    source=freeze_case['supplier'];source.write_bytes(source.read_bytes()+b'\nchanged original')
    with pytest.raises(ValueError):freeze(freeze_case)


def test_locally_valid_alternate_field_cannot_replace_the_now_cited_primary_model(freeze_case):
    param,pages,baseline,row=prepare(freeze_case,4)
    path=freeze_case['supplier'].with_name('primary-model-confirmation.pdf')
    text='设备型号：PRIMARY-80\n控温范围：-20~80℃'
    with pymupdf.open()as pdf:
        page=pdf.new_page();page.insert_text((40,50),text,fontname='china-s',fontsize=9);pdf.save(path)
    save(freeze_case['work']/'att_corpus/eq91_primary_confirm.json',{'seq':91,'file':path.name,
        'path':str(path),'source_file':path.name,'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'kind':'confirm','page_texts':[{'page':1,'text':text,'source':'recognition_import',
        'verification_status':'auto_passed','needs_review':False}]})
    original=judge_one(param,load_corpus(freeze_case['work']/'att_corpus')[91],[],
        allow_field_display=False,allow_response_normalization=False)
    proof=row['verified_source_claim']
    assert all(e['source_file']!=proof['source_file']for e in original['evidence'])
    with pytest.raises(ValueError):freeze(freeze_case,row)


def test_valid_source_display_proof_cannot_upgrade_an_unproved_additional_obligation(freeze_case):
    param,pages,baseline,row=prepare(freeze_case)
    param['text']+='且具有远程报警功能'
    save(freeze_case['work']/'requirements.json',{'devices':[{'seq':91,'name':'测试设备'}],
        'tech_params':[param],'star_clauses':[],'counts':{'tech_params':1}})
    save(freeze_case['work']/'devices.json',[{'seq':91,'name':'测试设备','params':[param]}])
    original=judge_one(param,pages,[],allow_response_normalization=False)
    assert original['verdict']=='无证据待确认'
    fake=deepcopy(row);fake['req_text']=param['text'];fake['verdict']='无偏离'
    fake['source_claim_replay']={'approved':True,'provider':'API'}
    with pytest.raises(ValueError):freeze(freeze_case,fake)

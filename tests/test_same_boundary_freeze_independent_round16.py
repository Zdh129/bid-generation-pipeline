"""Real assemble/validate/freeze of a display proof against original semantics."""
from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import pymupdf
import pytest

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'tools')]
from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze,save
from judge_deviations import judge_one,load_corpus
import supported_normalization as helper

CASES=[('核心容量：≥150L','核心容量：150L'),('典型重复性：≤0.01mg','典型重复性：0.01mg'),
    ('典型稳定时间：≤1.5 S','典型稳定时间：1.5 S'),
    ('工作条件：电源电压100-240V，频率50-60Hz，功率消耗≤45W。',
     '工作条件：电源电压100-240V，频率50-60Hz，功率消耗45W。'),
    ('附加功能：数显限温器，传感器偏差修正，温度过冲自整定，内部参数锁定，断电参数记忆内容积：≥230L。',
     '附加功能：数显限温器，传感器偏差修正，温度过冲自整定，内部参数锁定，断电参数\n记忆内容积：230L。')]


def prepare(case,index=0,parent=''):
    req,body=CASES[index];raw=parent+'型号：MODEL-A\n1、'+body+'\n2、其他参数：明确'
    path=case['supplier'];path.unlink()
    with pymupdf.open()as pdf:
        p=pdf.new_page();p.insert_text((25,50),raw,fontname='china-s',fontsize=7);pdf.save(path)
    digest=hashlib.sha256(path.read_bytes()).hexdigest();path.with_name('official.pdf').write_bytes(path.read_bytes())
    sources=[{'file':'official.pdf','page':1,'source_sha256':digest}]
    param={'id':'C-same-boundary','device_seq':91,'device':'仪器','param_n':1,'n':1,'index':1,'text':req,
        'star':False,'sources':sources,'needs_review':False}
    save(case['work']/'requirements.json',{'devices':[{'seq':91,'name':'仪器'}],'tech_params':[param],
        'star_clauses':[],'counts':{'tech_params':1}})
    save(case['work']/'devices.json',[{'seq':91,'name':'仪器','params':[param]}])
    save(case['work']/'att_corpus/eq91_confirm.json',{'seq':91,'file':path.name,'path':str(path),
        'source_file':path.name,'source_sha256':digest,'kind':'confirm','page_texts':[{
        'page':1,'text':raw,'source':'recognition_import','verification_status':'auto_passed','needs_review':False}]})
    pages=load_corpus(case['work']/'att_corpus')[91]
    original=judge_one(param,pages,[],allow_response_normalization=False)
    row=judge_one(param,pages,[]);case['judgement']=row
    return param,pages,original,row


@pytest.mark.parametrize('index',range(5))
def test_real_freeze_keeps_original_semantics_exact_actual_value_and_raw_domain(freeze_case,index):
    param,pages,old,row=prepare(freeze_case,index)
    assert old['verdict']in {'无偏离','正偏离'}and row['verdict']==old['verdict']
    assert row['verified_source_claim']['rule']=='same_literal_boundary_display'
    result=freeze(freeze_case,row)['clauses'][0]['effective'];proof=result['verified_source_claim']
    assert result['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
    assert result['offered_source_text']==CASES[index][1]and proof['semantic_approval']is False
    assert proof['semantic_graph']['source_value_literal']==proof['semantic_graph']['target_value_literal']
    if '典型'in param['text']:assert '典型'in result['offered_text']and proof['semantic_graph']['no_general_or_worst_case_guarantee']is True


@pytest.mark.parametrize('change',['value','unit','direction','scope','domain_type','approval_type','span_type',
    'raw','parent','following','parts','body','missing_top','missing_evidence','page'])
def test_all_mounted_forgery_cannot_be_frozen(freeze_case,change):
    param,pages,old,row=prepare(freeze_case,1);row=deepcopy(row);p=deepcopy(row['verified_source_claim'])
    if change=='value':p['semantic_graph']['source_value_literal']='0.001'
    elif change=='unit':p['semantic_graph']['source_unit_literal']='g'
    elif change=='direction':p['semantic_graph']['target_relation']='>='
    elif change=='scope':p['semantic_graph']['bound_scope']='worst_case'
    elif change=='domain_type':p['semantic_graph']['no_general_or_worst_case_guarantee']=1
    elif change=='approval_type':p['semantic_approval']=0
    elif change=='span_type':p['parent_context']['span'][0]=False
    elif change=='raw':p['raw_quote']='重复性：0.01mg'
    elif change=='parent':p['parent_context']['text']='要求值：'
    elif change=='following':p['following_boundary']['text']='可选配置：'
    elif change=='parts':p['parts'][0]['raw_text']='新值'
    elif change=='page':p['page']=2
    elif change=='body':row['offered_text']='典型重复性：≤0.001mg'
    row['verified_source_claim']=deepcopy(p)
    for e in row.get('evidence',[])+row.get('offered_components',[]):
        if e.get('verified_source_claim',{}).get('rule')=='same_literal_boundary_display':e['verified_source_claim']=deepcopy(p)
    if change=='missing_top':row.pop('verified_source_claim')
    elif change=='missing_evidence':
        for e in row['evidence']:e.pop('verified_source_claim',None)
    row['source_claim_replay']={'approved':True,'provider':'API'}
    with pytest.raises(ValueError):freeze(freeze_case,row)


@pytest.mark.parametrize('parent',['以下参数均为示例：\n','本页参数均为样例：\n','要求值：\n','以下均不提供：\n'])
def test_final_judge_and_actual_freeze_cannot_upgrade_a_scoped_source(freeze_case,parent):
    param,pages,old,row=prepare(freeze_case,0,parent)
    assert old['verdict']==row['verdict']=='无证据待确认'
    result=freeze(freeze_case,row)['clauses'][0]['effective']
    assert result['verdict']=='无证据待确认'and not result.get('verified_source_claim')


def test_current_source_sha_change_cannot_freeze_an_old_display_claim(freeze_case):
    param,pages,old,row=prepare(freeze_case)
    freeze_case['supplier'].write_bytes(freeze_case['supplier'].read_bytes()+b'\nchanged-original')
    with pytest.raises(ValueError):freeze(freeze_case,row)

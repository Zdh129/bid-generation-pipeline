from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from display_responses import freeze_segments,display_segment,validate_segments
from judge_deviations import judge_one


def case(tmp_path):
    text='电源要求：9V DC；环境温度：4-40℃'
    source=tmp_path/'annex.pdf';source.write_bytes(b'original requirements fixture')
    sha=hashlib.sha256(source.read_bytes()).hexdigest()
    req={'id':'different-project-id','device_seq':73,'device':'仪器','index':1,'param_n':2,'star':False,
         'text':text,'sources':[{'file':'annex.pdf','source_sha256':sha,'page':1}]}
    proof={'file':'brochure.pdf','page':2,'kind':'brochure','source_sha256':'a'*64,
           'source':'text_layer','verification_status':'auto_passed','needs_review':False,'text':'电源要求：12V DC'}
    judgement=judge_one(req,[proof],[])
    plan={'device_seq':73,'req_text':text,'source_file':'annex.pdf','source_sha256':sha,'source_page':1,
          'parts':['电源要求：9V DC；','环境温度：4-40℃']}
    result={'judgements':[judgement],'trace':[],'summary':{}}
    return req,source,plan,result


def test_freeze_keeps_parent_but_unproved_segment_stays_pending(tmp_path):
    req,source,plan,result=case(tmp_path);before=deepcopy(result)
    frozen=freeze_segments(result,{'tech_params':[req]},[plan],project={},resolve_source=lambda file:source)
    j=frozen['judgements'][0]
    assert result==before and j['verdict']=='负偏离'
    assert j['display_segments'][0]['verdict']=='负偏离'
    assert '12V' in j['display_segments'][0]['offered_text']
    assert j['display_segments'][1]['verdict'] in ['待确认','无证据待确认']
    assert j['display_segments'][1]['offered_text']=='【待确认】'
    validate_segments(j,req['sources'])


def test_stale_plan_and_tampered_segment_are_rejected(tmp_path):
    req,source,plan,result=case(tmp_path)
    bad=deepcopy(plan);bad['parts']=['电源要求：9V DC；','环境温度：5-40℃']
    with pytest.raises(ValueError):freeze_segments(result,{'tech_params':[req]},[bad],project={},resolve_source=lambda file:source)
    j=freeze_segments(result,{'tech_params':[req]},[plan],project={},resolve_source=lambda file:source)['judgements'][0]
    bad=deepcopy(j);bad['display_segments'][0]['span'][0]=False
    with pytest.raises(ValueError):validate_segments(bad)
    bad=deepcopy(j);bad['display_segments'][1]['verdict']='无偏离'
    with pytest.raises(ValueError):validate_segments(bad)
    bad=deepcopy(j);bad['display_segments'][0]['source_binding']['source_sha256']='b'*64
    with pytest.raises(ValueError):validate_segments(bad,req['sources'])
    bad=deepcopy(j);bad['display_segments'][0]['evidence'][0].update(file='foreign.pdf',page=99,source_sha256='f'*64)
    with pytest.raises(ValueError,match='父条款'):validate_segments(bad,req['sources'])
    bad=deepcopy(j);bad['display_segments'][0]['offered_text']='电源：42V DC'
    with pytest.raises(ValueError,match='追溯'):validate_segments(bad,req['sources'])
    with pytest.raises(ValueError):display_segment(j,'无关内容',[0,4])
    source.write_bytes(b'changed original')
    with pytest.raises(ValueError):freeze_segments(result,{'tech_params':[req]},[plan],project={},resolve_source=lambda file:source)

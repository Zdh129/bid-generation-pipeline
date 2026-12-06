from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pymupdf
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from source_claims import attest_source_page
from source_features import feature_claim_candidates,source_feature_receipt,replay_feature_claim,LocalSourceFeatureReceipt
from judge_deviations import judge_one


@pytest.fixture
def source_page(tmp_path):
    counter=0
    def make(text,**changes):
        nonlocal counter
        counter+=1;path=tmp_path/f'confirm{counter}.pdf'
        with pymupdf.open() as pdf:
            page=pdf.new_page();page.insert_text((40,50),text,fontname='china-s',fontsize=9);pdf.save(path)
        return attest_source_page({'file':path.name,'source_file':'d91/'+path.name,'source_path':str(path),
            'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'device_seq':91,'page':1,'kind':'confirm',
            'source':'reviewed_source','verification_status':'auto_passed','needs_review':False,'text':text,**changes})
    return make


def decide(requirement,pages):
    return judge_one({'id':'new-equipment-property','device_seq':91,'device':'仪器','param_n':1,'star':False,'text':requirement},pages,[])


@pytest.mark.parametrize('requirement,raw',[
    ('具有一键自动校准功能','基线校准\n一键自动校准\n光源\n5V,10W卤钨灯'),
    ('自动设定波长','波长设定：自动设定\n光度范围：-4~4A'),
    ('显示屏为触控屏','4、大尺寸彩页触摸屏操作。\n5、USB数据接口'),
])
def test_exact_feature_grammars_keep_full_raw_source_and_replay(source_page,requirement,raw):
    page=source_page(raw);candidate=feature_claim_candidates(requirement,page)[0];proof=source_feature_receipt(candidate)
    assert raw[slice(*proof['source_span'])]==proof['raw_quote']
    assert proof['parent_context']['text']==raw[slice(*proof['parent_context']['span'])]
    assert replay_feature_claim(requirement,[page],proof,candidate['text'])
    result=decide(requirement,[page])
    assert result['verdict']=='无偏离' and result['offered_text']==requirement
    assert result['offered_source_text']==proof['raw_quote']
    assert result['verified_source_claim']==proof
    bad=deepcopy(proof);bad['source_span'][0]+=1
    assert not replay_feature_claim(requirement,[page],bad,requirement)
    assert not replay_feature_claim(requirement,[page],proof,requirement+'0')


@pytest.mark.parametrize('requirement,raw',[
    ('具有一键自动校准功能','基线校准：自动校准'),
    ('具有一键自动校准功能','基线校准：一键自动校准（选配）'),
    ('具有一键自动校准及温度校准功能','基线校准：一键自动校准'),
    ('自动设定波长','温度设定：自动设定'),
    ('自动设定波长','波长设定：手动设定\n温度设定：自动设定'),
    ('自动设定波长','以下均不供货：\n波长设定：自动设定'),
    ('自动设定波长','未提供\n波长设定：自动设定'),
    ('自动设定波长','选配功能：\n技术参数：\n波长设定：自动设定'),
    ('自动设定波长','波长设定：自动设定\n仅用于特定样品'),
    ('显示屏为触控屏','触摸屏材质：钢化玻璃'),
    ('显示屏为触控屏','外接可选触摸屏操作。'),
    ('显示屏为触控屏','其他型号：\n大尺寸触摸屏操作。'),
    ('显示屏为LCD触控屏','大尺寸彩页触摸屏操作。'),
    ('显示屏为HMI触控屏','大尺寸彩页触摸屏操作。'),
    ('显示屏为7英寸触控屏','大尺寸彩页触摸屏操作。'),
])
def test_atomic_features_do_not_borrow_objects_modes_or_supply_scope(source_page,requirement,raw):
    page=source_page(raw)
    assert not feature_claim_candidates(requirement,page)
    assert decide(requirement,[page])['verdict'] not in {'无偏离','正偏离'}


def test_json_flags_and_changed_receipt_identity_do_not_approve_features(source_page):
    requirement='自动设定波长';page=source_page('波长设定：自动设定')
    candidate=feature_claim_candidates(requirement,page)[0];proof=source_feature_receipt(candidate)
    clone=json.loads(json.dumps(page));clone['approved']=True;clone['human_verified']=True
    assert not feature_claim_candidates(requirement,clone)
    assert source_feature_receipt(json.loads(json.dumps(candidate))) is None
    with pytest.raises(TypeError):LocalSourceFeatureReceipt(json.dumps(proof))
    for changes in [{'kind':'brochure'},{'page':True},{'device_seq':92},{'source_sha256':'a'*64},
                    {'source_column':'required'},{'text':page['text']+'（选配）'}]:
        assert not feature_claim_candidates(requirement,{**page,**changes})
    path=Path(page['source_path']);path.write_bytes(path.read_bytes()+b'\n')
    assert source_feature_receipt(candidate) is None
    assert not replay_feature_claim(requirement,[page],proof,requirement)


def test_unrelated_optional_accessory_paragraph_does_not_qualify_later_explicit_property(source_page):
    page=source_page('根据用户要求可选配不同样品架等多种附件。\n测光方式：透过率、吸光度\n波长设定：自动设定\n光度范围：-4~4A')
    result=decide('自动设定波长',[page])
    assert result['verdict']=='无偏离' and result['offered_text']=='自动设定波长'


def test_conflicting_same_property_declarations_are_not_cherry_picked(source_page):
    for pages in (
        [source_page('波长设定：自动设定\n波长设定：手动设定')],
        [source_page('波长设定：自动设定'),source_page('波长设定：手动设定')],
    ):
        assert decide('自动设定波长',pages)['verdict'] not in {'无偏离','正偏离'}

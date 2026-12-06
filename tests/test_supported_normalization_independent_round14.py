"""Independent lossless supported-response projection and cited-source gates."""
from copy import deepcopy
import importlib.util
import os
from pathlib import Path
import sys
import pytest

from test_feature_binding_independent_round11 import local_pages
from test_field_projection_independent_round12 import HEADER,ROW

ROOT=Path(__file__).resolve().parents[1]
if (ROOT/'tools/supported_normalization.py').is_file()and os.environ.get('SUPPORTED_NORMALIZATION_TEST_TARGET')!='staged':
    import supported_normalization as normalization
else:
    path=ROOT.parent/'测试记录/95分优化/既有响应归一化路线/staged/supported_normalization.py'
    spec=importlib.util.spec_from_file_location('independent_supported_normalization',path)
    normalization=importlib.util.module_from_spec(spec);spec.loader.exec_module(normalization)

MODAL_REQ='发生器内置空气压缩机，能同时产生高纯氮气和空气'
MODAL='发生器内置空气压缩机，能够同时产生高纯氮气和空气。'
F1000='1000N 力传感器1 个，用于HD-604-S 微机控制恒应力压力试验\n机配套瓶盖拉拔力试验'
F50='50N 力传感器1 个，HD-B609B-S 伺服电脑式剥离强度试验机上\n配套90 度剥离试验'
HIGHLOW='温度波动度:高温:±0.5℃\n低温:±1℃'
MODES='使用温度范围：培养：RT+5-80℃干燥：80-300℃'
MODES_REQ='使用温度范围：培养：RT+5-80℃；干燥：80-300℃'
CASES=[
    (MODAL_REQ,'型号：LOCAL-MODEL\n1、'+MODAL+'\n2、其他参数：明确','confirm'),
    (F1000.replace('\n','')+'；','制造商技术参数确认函\n1、夹具名称及数量：'+F1000+'；\n2、其他配置：明确','confirm'),
    (F50.replace('\n','')+'。','制造商技术参数确认函\n1、夹具名称及数量：'+F50+'。\n本地仪器有限公司\n2026年10月17日','confirm'),
    ('温度波动度：高温：±0.5℃低温：±1℃','型号：LOCAL-MODEL\n1、'+HIGHLOW+'\n2、内容积：250L','confirm'),
    ('控温范围：-10℃—70℃',HEADER+'\n'+ROW,'brochure'),
    (MODES_REQ,'技术参数：\n型号：LOCAL-MODEL\n性能：'+MODES+'\n温度分辨率：0.1℃','other'),
]


def semantic(proof,body,**changes):
    evidence={key:proof[key]for key in ['file','page','kind','source_file','source_path','source_sha256']}
    evidence['snippet']=proof['source_body_before_normalization']
    return dict(verdict='无偏离',offered_text=body,offered_source_text=evidence['snippet'],
        evidence=[evidence],source_conflict=False,needs_project_confirmation=False,**changes)


@pytest.mark.parametrize('req,raw,kind',CASES)
def test_all_six_complete_source_normalizations_preserve_raw_values_and_source_span(local_pages,req,raw,kind):
    page=local_pages.page(raw,kind=kind);candidate=normalization.normalization_candidates(req,page)[0]
    proof=normalization.normalization_receipt(candidate)
    assert candidate['text']==req
    assert proof['semantic_approval']is False
    assert raw[slice(*proof['source_span'])]==proof['raw_quote']
    for part in proof['parts']:assert raw[slice(*part['span'])]==part['raw_text']
    for field in ['parent_context','following_boundary']:assert raw[slice(*proof[field]['span'])]==proof[field]['text']
    assert normalization.replay_normalization(req,[page],proof,req)
    original=semantic(proof,proof['source_body_before_normalization'])
    result=normalization.normalize_supported_result(req,[page],original)
    assert result['verdict']==original['verdict']and result['offered_text']==req
    assert result['offered_source_text']==proof['raw_quote']
    assert normalization.replay_supported_normalization(req,[page],proof,req,original)


@pytest.mark.parametrize('index,alter',[
    (0,lambda x:x.replace('同时产生','分别产生')),
    (0,lambda x:x.replace('高纯氮气和空气','高纯氮气')),
    (1,lambda x:x.replace('1000N','900N')),
    (1,lambda x:x.replace('1 个','2 个')),
    (1,lambda x:x.replace('HD-604-S','HD-606-S')),
    (2,lambda x:x.replace('90 度','180 度')),
    (3,lambda x:x.replace('高温:±0.5℃\n低温:±1℃','高温:±1℃\n低温:±0.5℃')),
    (4,lambda x:x.replace('-10~70℃','-9~70℃')),
    (5,lambda x:x.replace('RT+5','5')),
    (5,lambda x:x.replace('培养：RT+5-80℃干燥：80-300℃','干燥：RT+5-80℃培养：80-300℃')),
])
def test_changed_object_quantity_model_endpoint_or_mode_cannot_be_normalized_to_request(local_pages,index,alter):
    req,raw,kind=CASES[index]
    assert not normalization.normalization_candidates(req,local_pages.page(alter(raw),kind=kind))


@pytest.mark.parametrize('parent',['可选配置：','以下均不提供：','仅供参考：','招标参数：','要求值：',
    '典型数据：','以下均为典型数据：','样品条件：指定粉末','测试条件：实验室条件'])
def test_parent_role_or_negative_limits_remain_even_for_previously_supported_fixture(local_pages,parent):
    for req,raw,kind in CASES:
        assert not normalization.normalization_candidates(req,local_pages.page(parent+'\n'+raw,kind=kind))


def test_multiline_fixture_value_does_not_drop_suffix_conditions_or_decimal_tail(local_pages):
    req,raw,kind=CASES[1]
    for added in ['\n仅限指定样品','\n选配供货','\n50.0N附加限制']:
        changed=raw.replace('；\n2、',added+'；\n2、')
        assert not normalization.normalization_candidates(req,local_pages.page(changed,kind=kind))


@pytest.mark.parametrize('change',[{'verdict':'无证据待确认'},{'verdict':'负偏离'},
    {'source_conflict':True},{'needs_project_confirmation':True},{'evidence':[]}])
def test_display_bridge_requires_original_determined_confirmed_and_cited_positive(local_pages,change):
    req,raw,kind=CASES[1];page=local_pages.page(raw,kind=kind)
    proof=normalization.normalization_receipt(normalization.normalization_candidates(req,page)[0])
    original=semantic(proof,proof['source_body_before_normalization']);original.update(change)
    result=normalization.normalize_supported_result(req,[page],original)
    assert result==original
    assert not normalization.replay_supported_normalization(req,[page],proof,req,original)


def test_uncited_alternate_page_is_not_allowed_to_replace_a_supported_source(local_pages):
    req,raw,kind=CASES[1];first=local_pages.page(raw,kind=kind);other=local_pages.page(raw,kind=kind)
    proof=normalization.normalization_receipt(normalization.normalization_candidates(req,first)[0])
    original=semantic(proof,'独立已采用的真实源正文')
    # Identical visible text in another actual file still has a different source identity.
    assert normalization.normalize_supported_result(req,[other],original)==original
    assert not normalization.replay_supported_normalization(req,[other],proof,req,original)


def test_plain_json_changed_source_bytes_or_lossy_proof_cannot_self_issue_normalization(local_pages):
    req,raw,kind=CASES[1];page=local_pages.page(raw,kind=kind)
    candidate=normalization.normalization_candidates(req,page)[0];proof=normalization.normalization_receipt(candidate)
    for change in [{'_local_source_page_receipt':str(page['_local_source_page_receipt'])},{'source_column':False},
        {'device_seq':92},{'page':True},{'source_sha256':'0'*64},{'text':raw+'\n未提供'}]:
        changed=dict(page,**change)
        assert not normalization.normalization_candidates(req,changed)
        assert not normalization.replay_normalization(req,[changed],proof,req)
    assert normalization.normalization_receipt(dict(candidate,_verified_supported_normalization_receipt=str(candidate['_verified_supported_normalization_receipt'])))is None
    for field in ['source_span','parent_context','following_boundary','parts','semantic_graph','semantic_approval']:
        changed=deepcopy(proof)
        if field=='source_span':changed[field][0]+=1
        elif field=='parts':changed[field][0]['raw_text']='伪标签'
        elif field=='parent_context':changed[field]['text']='招标要求：'
        elif field=='following_boundary':changed[field]['text']='可选配置：'
        elif field=='semantic_graph':changed[field]['all_models_quantities_units_and_uses_retained']=False
        else:changed[field]=True
        assert not normalization.replay_normalization(req,[page],changed,req)
    source=Path(page['source_path']);source.write_bytes(source.read_bytes()+b'\nchanged source')
    assert not normalization.normalization_candidates(req,page)

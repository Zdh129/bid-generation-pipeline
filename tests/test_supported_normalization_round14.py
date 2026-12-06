"""Focused local-physical source and display-only normalization boundaries."""
from copy import deepcopy
from pathlib import Path
import json
import pytest

from test_feature_binding_independent_round11 import local_pages
from supported_normalization import (normalization_candidates,normalization_receipt,
    replay_normalization,normalize_supported_result,replay_supported_normalization)

HEADER='型号\t容积\t外形尺寸/内胆尺寸W*D*H（mm）\t控温范围℃\t控湿范围%RH\t备注'
ROW='HSD-150\t0.15m³\t580*540*1290/480*480*710\t-10~70℃\t40%-95%\t温度精度：0.1℃；波动度≤1℃；均匀度：±1.5℃'
CASES=[
 ('发生器内置空气压缩机，能同时产生高纯氮气和空气',
  '型号：N-1\n1.发生器内置空气压缩机，能够同时产生高纯氮气和空气。\n2.氮气流量：1000ml/min','confirm'),
 ('1000N力传感器1个，用于HD-604-S微机控制恒应力压力试验机配套瓶盖拉拔力试验；',
  '设备名称：拉力试验机夹具配置\n6、夹具名称及数量：1000N力传感器1个，用于HD-604-S微机控制恒应力压力试验\n机配套瓶盖拉拔力试验；\n7、名称及数量：其他夹具1套','confirm'),
 ('50N力传感器1个，HD-B609B-S伺服电脑式剥离强度试验机上配套90度剥离试验。',
  '设备名称：拉力试验机夹具配置\n7、夹具名称及数量：50N力传感器1个，HD-B609B-S伺服电脑式剥离强度试验机上\n配套90度剥离试验。\n广东海达器有限公司\n2026年10月17日','confirm'),
 ('温度波动度：高温：±0.5℃低温：±1℃',
  '型号：LRH-250F\n3.温度波动度:高温:±0.5℃\n低温:±1℃\n3.内容积:250L','confirm'),
 ('控温范围：-10℃—70℃',HEADER+'\n'+ROW,'brochure'),
 ('使用温度范围：培养：RT+5-80℃；干燥：80-300℃',
  '技术参数：\n型号：GP-230BE\n性能：使用温度范围：培养：RT+5-80℃干燥：80-300℃\n温度分辨率：0.1℃','other'),
]


def semantic(page,body,verdict='无偏离'):
    e={**{k:page.get(k) for k in ('file','page','kind','source_file','source_path','source_sha256')},
       'source':page.get('source'),'snippet':body}
    return {'device_seq':page['device_seq'],'verdict':verdict,'source_conflict':False,
            'offered_text':body,'offered_source_text':body,'evidence':[e],'offered_components':[]}


@pytest.mark.parametrize('req,raw,kind',CASES)
def test_six_complete_source_forms_replay_and_keep_exact_physical_spans(local_pages,req,raw,kind):
    page=local_pages.page(raw,kind=kind)
    candidates=normalization_candidates(req,page)
    assert len(candidates)==1
    c=candidates[0];p=normalization_receipt(c)
    assert p['semantic_approval'] is False and c['text']==req
    assert raw[slice(*p['source_span'])]==p['raw_quote']
    assert raw[slice(*p['parent_context']['span'])]==p['parent_context']['text']
    assert raw[slice(*p['following_boundary']['span'])]==p['following_boundary']['text']
    for part in p['parts']:assert raw[slice(*part['span'])]==part['raw_text']
    assert replay_normalization(req,[page],p,req)
    old=semantic(page,p['source_body_before_normalization'])
    new=normalize_supported_result(req,[page],old)
    assert new['verdict']==old['verdict'] and new['offered_text']==req
    assert new['offered_source_text']==p['raw_quote']
    assert replay_supported_normalization(req,[page],p,req,old)


@pytest.mark.parametrize('change',[
 {'approved':True,'trusted':False}, {'source_column':'required'}, {'offered_column':True},
 {'_verified_offered_column_receipt':{}}, {'device_seq':True}, {'page':True},
 {'verification_status':'needs_review'}, {'needs_review':True},
])
def test_provider_flags_and_invalid_local_roles_never_issue_a_normalization(local_pages,change):
    req,raw,kind=CASES[0]
    assert normalization_candidates(req,local_pages.page(raw,kind=kind,**change))==[]


@pytest.mark.parametrize('parent',['选配功能：','以下均不提供：','本页仅供参考：','以下仅为典型数据：',
    '招标参数：','要求值：','其他型号：'])
def test_complete_parent_scope_cannot_be_discarded(local_pages,parent):
    for req,raw,kind in CASES:
        assert normalization_candidates(req,local_pages.page(parent+'\n技术参数：\n'+raw,kind=kind))==[]


@pytest.mark.parametrize('case,changed_req',[
 (0,'发生器内置空气压缩机，能产生高纯氮气'),
 (0,'发生器内置空气压缩机，能同时产生高纯氮气和空气，并支持远程报警'),
 (1,CASES[1][0].replace('1000N','50N')),
 (1,CASES[1][0].replace('HD-604-S','HD-B609B-S')),
 (1,CASES[1][0].replace('1个','2个')),
 (2,CASES[2][0].replace('90度','180度')),
 (3,CASES[3][0].replace('高温：±0.5℃低温：±1℃','高温：±1℃低温：±0.5℃')),
 (4,'控温范围：10℃—70℃'),(4,'控温范围：-20℃—80℃'),
 (4,'控温范围：-10K—70K'),(4,'控温范围：-10℃—70℃，且具有远程报警功能'),
 (5,CASES[5][0].replace('RT+5','5')),
 (5,CASES[5][0].replace('培养：RT+5-80℃；干燥：80-300℃','培养：80-300℃；干燥：RT+5-80℃')),
])
def test_no_actual_value_model_unit_atom_or_mode_can_be_replaced(local_pages,case,changed_req):
    req,raw,kind=CASES[case]
    assert normalization_candidates(changed_req,local_pages.page(raw,kind=kind))==[]


@pytest.mark.parametrize('tail',['仅供参考','仅用于规定样品','温度条件：20℃','50.0N'])
def test_a_continuation_cannot_be_mistaken_for_a_new_field_boundary(local_pages,tail):
    req,raw,kind=CASES[1]
    raw=raw.replace('\n7、名称及数量：其他夹具1套','\n'+tail+'\n7、名称及数量：其他夹具1套')
    assert normalization_candidates(req,local_pages.page(raw,kind=kind))==[]


def test_display_requires_determined_unchanged_original_cited_source(local_pages):
    req,raw,kind=CASES[3];page=local_pages.page(raw,kind=kind)
    c=normalization_candidates(req,page)[0];p=normalization_receipt(c)
    original=semantic(page,p['source_body_before_normalization'])
    for changes in [{'verdict':'无证据待确认'},{'verdict':'负偏离'},{'source_conflict':True},{'evidence':[]}]:
        old={**original,**changes}
        assert normalize_supported_result(req,[page],old) is old
        assert not replay_supported_normalization(req,[page],p,req,old)
    for key in ['file','page','kind','source_sha256','source_path','source_file']:
        old=deepcopy(original);old['evidence'][0][key]='uncited'
        assert normalize_supported_result(req,[page],old) is old
        assert not replay_supported_normalization(req,[page],p,req,old)
    old=deepcopy(original);old['evidence'][0]['snippet']='内容积：250L'
    assert normalize_supported_result(req,[page],old) is old


def test_receipt_cannot_be_serialized_or_forged_and_replay_checks_every_graph_part(local_pages):
    req,raw,kind=CASES[4];page=local_pages.page(raw,kind=kind)
    c=normalization_candidates(req,page)[0];p=normalization_receipt(c)
    key='_verified_supported_normalization_receipt'
    assert normalization_receipt(dict(c,**{key:str(c[key])})) is None
    assert normalization_receipt(dict(c,text=req+'，含选配')) is None
    assert normalization_receipt(dict(c,_supported_normalization_original_page_text=raw+'\n改写')) is None
    assert normalization_receipt(dict(c,**{key:json.dumps(p),'approved':True})) is None
    for key in ['semantic_graph','parts','parent_context','following_boundary','source_span',
                'base_source_claim','claimed_body','semantic_approval','source_body_before_normalization']:
        changed=deepcopy(p)
        changed[key]=not changed[key] if isinstance(changed[key],bool) else {'forged':True}
        assert not replay_normalization(req,[page],changed,req),key
    altered=deepcopy(p);altered['base_source_claim']['source_table_model']='HSD-250'
    assert not replay_normalization(req,[page],altered,req)
    assert not replay_normalization(req,[page,page],p,req)
    path=Path(page['source_path']);path.write_bytes(path.read_bytes()+b'\nchanged original')
    assert normalization_receipt(c) is None and not replay_normalization(req,[page],p,req)

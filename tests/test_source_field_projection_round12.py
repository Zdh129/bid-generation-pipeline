from copy import deepcopy
import hashlib
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from source_claims import attest_source_page
from source_field_projection import (build_field_projection, field_projection_receipt,
    replay_field_projection, LocalSourceFieldProjectionReceipt)


TABLE = ('性能指标\n6.工作环境：温度5－35℃，湿度85%RH以下，无腐蚀性气体\n'
 '型号\t容积\t外形尺寸/内胆尺寸W*D*H（mm）\t控温范围℃\t控湿范围%RH\t备注\n'
 'HSD-150\t0.15m³\t580*540*1290/480*480*710\t-10~70℃\t40%-95%\t温度精度：0.1℃；波动度≤1℃；均匀度：±1.5℃')
CAPACITY = '参数确认函\n设备型号：RPX-150B\n★核心容量:150L\n★控温范围:有光照10～50℃无光照0～50℃\n'
MODES = '技术参数：\n型号：GP-230BE\n性能：使用温度范围：培养：RT+5-80℃干燥：80-300℃\n温度分辨率：0.1℃\n'


@pytest.fixture
def local_page(tmp_path):
    import pymupdf
    source = tmp_path / 'original.pdf'
    with pymupdf.open() as pdf:
        pdf.new_page(); pdf.save(source)
    def page(text):
        return attest_source_page({'file':source.name,'kind':'confirm','page':1,
            'source_file':source.name,'source_path':str(source),
            'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'verification_status':'auto_passed','needs_review':False,'device_seq':34,'text':text})
    return page


@pytest.mark.parametrize('text,req,body', [
    (TABLE,'控温范围：-10℃—70℃','控温范围：-10~70℃'),
    (CAPACITY,'核心容量:不小于150L','核心容量:150L'),
    (MODES,'使用温度范围：培养：RT+5-80℃；干燥：80-300℃','使用温度范围：培养：RT+5-80℃干燥：80-300℃')])
def test_only_complete_actual_source_values_are_projected_with_replay(local_page,text,req,body):
    page = local_page(text)
    candidate = build_field_projection(req,page); assert candidate
    assert candidate['text'] == body
    proof = field_projection_receipt(candidate); assert proof
    assert proof['semantic_approval'] is False
    a,b = proof['source_span']; assert text[a:b] == proof['raw_quote']
    for part in proof['parts']:
        a,b = part['span']; assert text[a:b] == part['raw_text']
    assert replay_field_projection(req,[page],proof,body)
    assert not replay_field_projection(req,[page],proof,body.replace('150','149').replace('70','69').replace('300','299'))


def test_actual_value_is_never_replaced_by_requirement_threshold(local_page):
    page = local_page(CAPACITY.replace('150L','250L'))
    candidate = build_field_projection('核心容量:不小于150L',page)
    assert candidate['text'] == '核心容量:250L'
    assert '不小于' not in candidate['text']


@pytest.mark.parametrize('text,req', [
    (TABLE.replace('控温范围℃\t控湿范围%RH','控湿范围%RH\t控温范围℃'),'控温范围：-10℃—70℃'),
    (TABLE.replace('-10~70℃','40%-95%'),'控温范围：-10℃—70℃'),
    (TABLE+'\nHSD-250\t0.25m³\t600*600*1600\t-20~80℃\t40%-95%\t同上','控温范围：-10℃—70℃'),
    (TABLE+'\n仅在空载条件下有效','控温范围：-10℃—70℃'),
    (CAPACITY.replace('150L','150L（典型值）'),'核心容量:不小于150L'),
    (CAPACITY.replace('\n★控温范围','\n仅用于设备A\n★控温范围'),'核心容量:不小于150L'),
    (CAPACITY.replace('设备型号：RPX-150B','设备型号：RPX-150B\n设备型号：RPX-250B'),'核心容量:不小于150L'),
    (MODES.replace('RT+5-80℃','5-80℃'),'使用温度范围：培养：RT+5-80℃；干燥：80-300℃'),
    (MODES.replace('干燥：80-300℃',''),'使用温度范围：培养：RT+5-80℃；干燥：80-300℃'),
    (MODES.replace('培养：RT+5-80℃干燥：80-300℃','培养：80-300℃干燥：RT+5-80℃'),'使用温度范围：培养：RT+5-80℃；干燥：80-300℃'),
    (MODES.replace('80-300℃','80-300℃（空载）'),'使用温度范围：培养：RT+5-80℃；干燥：80-300℃'),
])
def test_ambiguous_columns_models_conditions_and_incomplete_modes_refuse(local_page,text,req):
    assert build_field_projection(req,local_page(text)) is None


@pytest.mark.parametrize('prefix', ['以下均不配：\n','本节未配：\n','本页不作为供货承诺：\n',
    '仅供参考：\n','采购要求：\n','以下仅用于设备A：\n'])
def test_parent_negative_reference_requirement_scope_refuses(local_page,prefix):
    assert build_field_projection('核心容量:不小于150L',local_page(prefix+CAPACITY)) is None


def test_json_flags_or_serialized_receipts_cannot_mint_projection(local_page):
    page = local_page(CAPACITY)
    raw = dict(page); raw.pop('_local_source_page_receipt')
    assert build_field_projection('核心容量:不小于150L',raw) is None
    candidate = build_field_projection('核心容量:不小于150L',page)
    proof = field_projection_receipt(candidate)
    candidate['_verified_source_field_projection_receipt'] = str(candidate['_verified_source_field_projection_receipt'])
    assert field_projection_receipt(candidate) is None
    with pytest.raises(TypeError): LocalSourceFieldProjectionReceipt('{}')
    changed = deepcopy(proof); changed['actual_value']='149L'
    assert not replay_field_projection('核心容量:不小于150L',[page],changed,'核心容量:150L')


@pytest.mark.parametrize('role',['source_column','offered_column','_verified_offered_column_receipt'])
def test_explicit_column_roles_and_receipt_mutations_refuse(local_page,role):
    page = local_page(CAPACITY); page[role]='required'
    assert build_field_projection('核心容量:不小于150L',page) is None
    clean = local_page(CAPACITY)
    candidate = build_field_projection('核心容量:不小于150L',clean);candidate[role]='offered'
    assert field_projection_receipt(candidate) is None


def test_page_or_original_source_mutations_stale_receipts(local_page):
    page=local_page(CAPACITY);candidate=build_field_projection('核心容量:不小于150L',page)
    proof=field_projection_receipt(candidate)
    changed=dict(page);changed['text']=CAPACITY.replace('150L','250L')
    assert not replay_field_projection('核心容量:不小于150L',[changed],proof,'核心容量:150L')
    Path(page['source_path']).write_bytes(b'changed original')
    assert field_projection_receipt(candidate) is None
    assert not replay_field_projection('核心容量:不小于150L',[page],proof,'核心容量:150L')

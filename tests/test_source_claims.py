from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from source_claims import (LocalSourcePageReceipt, LocalSourceClaimReceipt, attest_source_page,
    build_field_claim, source_claim_receipt, replay_field_claim)


@pytest.fixture
def page_factory(tmp_path):
    counter = 0
    def make(text):
        nonlocal counter
        counter += 1
        path = tmp_path / f'source{counter}.pdf'
        with pymupdf.open() as pdf:
            page = pdf.new_page(); page.insert_text((40, 50), text, fontname='china-s', fontsize=9)
            pdf.save(path)
        return {'source_file': 'device91/' + path.name, 'source_path': str(path),
            'source_sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'file': path.name,
            'page': 1, 'device_seq': 91, 'text': text, 'kind': 'confirm',
            'verification_status': 'auto_passed', 'needs_review': False}
    return make


@pytest.mark.parametrize('body', ['90 度剥离夹具1 套', '打包带拉伸夹具1 套', '瓶盖拉拔力夹具1 套',
    '胶带取样器1 套（5 组）', '手提袋静态挂钩夹具1 套'])
def test_complete_named_quantity_value_has_reversible_source_spans(page_factory, body):
    page = attest_source_page(page_factory('设备名称：测试设备\n1、夹具名称及数量：' + body + '；\n'))
    candidate = build_field_claim(body + '；', page)
    assert candidate['text'] == body
    proof = source_claim_receipt(candidate)
    assert page['text'][slice(*proof['source_span'])] == proof['raw_quote']
    assert page['text'][slice(*proof['value_span'])] == body
    assert page['text'][slice(*proof['parent_context']['span'])] == proof['parent_context']['text']
    assert replay_field_claim(body, [page], proof, body + '。')
    changed = deepcopy(proof); changed['value_span'][0] += 1
    assert not replay_field_claim(body, [page], changed, body)
    assert not replay_field_claim(body, [page], proof, body.replace('1', '2'))


def test_accessory_field_closes_before_an_independent_optional_section(page_factory):
    page = attest_source_page(page_factory('型号：设备A\n附属品：隔板：2 件\n隔板架：4 件\n可增加配置：打印机、WIFI。\n'))
    candidate = build_field_claim('隔板架：4 件', page)
    proof = source_claim_receipt(candidate)
    assert candidate['text'] == '隔板架：4 件'
    assert '可增加配置' in proof['following_boundary']['raw_quote']
    assert page['text'][slice(*proof['following_boundary']['span'])] == proof['following_boundary']['text']
    assert replay_field_claim('隔板架：4 件', [page], proof, candidate['text'])


def test_json_approval_or_serialized_receipt_does_not_create_runtime_authority(page_factory):
    page = page_factory('夹具名称及数量：夹具1套；')
    page['_local_source_page_receipt'] = json.dumps({'protocol': 'local_source_page_v1', 'approved': True})
    assert build_field_claim('夹具1套', page) is None
    with pytest.raises(TypeError):
        LocalSourcePageReceipt('{}')
    with pytest.raises(TypeError):
        LocalSourceClaimReceipt('{}')


def test_positive_technical_negation_words_do_not_mean_non_supply(page_factory):
    page = attest_source_page(page_factory('不同实验要求\n采用不锈钢\n流量不低于20\n数量不少于1\n无油结构\n夹具名称及数量：夹具1套；'))
    assert build_field_claim('夹具1套', page)['text'] == '夹具1套'


@pytest.mark.parametrize('prefix', ['以下均不供货：\n', '不提供\n', '仅供参考：\n', '选配：\n',
    '需另购：\n', '招标要求：\n', '采购要求：\n', '需求参数：\n', '以下均无：\n',
    '其他型号：\n', '对照设备：\n', '以下均不配：\n', '本节未配：\n', '本页不作为供货承诺：\n'])
def test_parent_denial_optional_or_requirement_role_cannot_be_removed(page_factory, prefix):
    page = attest_source_page(page_factory(prefix + '夹具名称及数量：夹具1套；'))
    assert build_field_claim('夹具1套', page) is None


def test_cannot_shorten_values_join_lines_or_drop_postfix_constraints(page_factory):
    for text in ['夹具名称及数量：夹具1套（5组）；', '夹具名称及数量：夹具1套，仅用于设备A；',
                 '夹具名称及数量：夹具1套\n（仅用于设备A）', '夹具名称及数量：夹具1套；\n不提供',
                 '夹具名称及数量：夹具1套；\n仅适用于5g样品',
                 '夹具名称及数量：夹具1套；\n50.0N续说明',
                 '夹具名称及数量：夹具1套：无']:
        assert build_field_claim('夹具1套', attest_source_page(page_factory(text))) is None


def test_page_text_source_identity_and_original_mutation_invalidate_receipts(page_factory):
    page = attest_source_page(page_factory('夹具名称及数量：夹具1套；'))
    candidate = build_field_claim('夹具1套', page); proof = source_claim_receipt(candidate)
    for changes in [{'text': page['text'] + '选配'}, {'page': True}, {'device_seq': 92}, {'kind': 'brochure'}, {'source_sha256': '0' * 64}]:
        changed = dict(page, **changes)
        assert build_field_claim('夹具1套', changed) is None
        assert not replay_field_claim('夹具1套', [changed], proof, '夹具1套')
    path = Path(page['source_path']); path.write_bytes(path.read_bytes() + b'\n')
    assert source_claim_receipt(candidate) is None
    assert not replay_field_claim('夹具1套', [page], proof, '夹具1套')

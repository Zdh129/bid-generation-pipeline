"""A locally replayable old claim cannot override current same-object denial."""
from copy import deepcopy
import hashlib
from pathlib import Path
import sys

import pymupdf
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_global_machine_positive_independent import make_case, save, freeze, judge_deviations
from source_claims import replay_field_claim


def add_other_source(case, text, seq=91):
    source = case['source'].with_name('second.pdf')
    with pymupdf.open() as doc:
        page = doc.new_page(); page.insert_text((40, 50), text, fontname='china-s', fontsize=10)
        doc.save(source)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    save(case['work'] / 'att_corpus/eq_other_confirm.json', {'seq': seq, 'file': source.name,
        'path': str(source), 'source_file': source.name, 'source_sha256': digest, 'kind': 'confirm',
        'page_texts': [{'page': 1, 'text': text, 'source': 'recognition_import',
            'verification_status': 'auto_passed', 'needs_review': False}]})
    return judge_deviations.load_corpus(case['work'] / 'att_corpus')[91]


@pytest.mark.parametrize('denial', [
    '胶带取样器：本机不提供胶带取样器',
    '胶带取样器：本机无法配备胶带取样器',
    '胶带取样器未包含在本机供货范围',
])
def test_current_same_object_denial_without_numeric_quantity_withdraws_old_typed_support(tmp_path, denial):
    requirement = '胶带取样器1套（5组）'
    c = make_case(tmp_path, requirement,
        '投标型号：QA-GLOBAL\n1、夹具名称及数量：胶带取样器1套（5组）；')
    old = deepcopy(c['judgement'])
    assert old['verdict'] == '无偏离'
    assert old['verified_source_claim']['protocol'] == 'closed_field_v1'
    pages = add_other_source(c, '投标型号：QA-GLOBAL\n' + denial)
    assert replay_field_claim(c['parameter'], pages, old['verified_source_claim'],
        old['verified_source_claim']['claimed_body'])
    current = judge_deviations.judge_one(c['parameter'], pages,
        judge_deviations.parse_explicit_deviations(pages))
    assert current['verdict'] not in {'无偏离', '正偏离', '响应'}
    with pytest.raises(ValueError):
        freeze(c, old)


@pytest.mark.parametrize('other', [
    '蓝牙模块不提供；胶带取样器1套（5组）',
    '胶带取样器采用无油结构',
    '胶带取样器采用不锈钢结构',
    '胶带取样器数量不低于1套（5组）',
])
def test_unrelated_denial_and_nonnegative_qualifiers_do_not_withdraw_same_object(tmp_path, other):
    c = make_case(tmp_path, '胶带取样器1套（5组）',
        '投标型号：QA-GLOBAL\n1、夹具名称及数量：胶带取样器1套（5组）；')
    pages = add_other_source(c, '投标型号：QA-GLOBAL\n' + other)
    current = judge_deviations.judge_one(c['parameter'], pages,
        judge_deviations.parse_explicit_deviations(pages))
    assert current['verdict'] == '无偏离'
    assert freeze(c, current)['clauses'][0]['effective']['verdict'] == '无偏离'


def test_other_device_denial_cannot_supply_this_devices_negative_atom(tmp_path):
    c = make_case(tmp_path, '胶带取样器1套（5组）',
        '投标型号：QA-GLOBAL\n1、夹具名称及数量：胶带取样器1套（5组）；')
    pages = add_other_source(c, '投标型号：OTHER-92\n本机不提供胶带取样器', seq=92)
    current = judge_deviations.judge_one(c['parameter'], pages,
        judge_deviations.parse_explicit_deviations(pages))
    assert current['verdict'] == '无偏离'
    assert freeze(c, current)['clauses'][0]['effective']['verdict'] == '无偏离'


@pytest.mark.parametrize('unrelated_note', ['其他型号资料另附。', '招标要求中其他部件另见说明。'])
@pytest.mark.parametrize('separator', ['\n备注：', '；'])
def test_explicit_current_instrument_denial_is_not_erased_by_an_unrelated_note(tmp_path, unrelated_note, separator):
    c = make_case(tmp_path, '胶带取样器1套（5组）',
        '投标型号：QA-GLOBAL\n1、夹具名称及数量：胶带取样器1套（5组）；')
    pages = add_other_source(c, '投标型号：QA-GLOBAL\n本机不提供胶带取样器' + separator + unrelated_note)
    current = judge_deviations.judge_one(c['parameter'], pages,
        judge_deviations.parse_explicit_deviations(pages))
    assert current['verdict'] not in {'无偏离', '正偏离', '响应'}
    with pytest.raises(ValueError):
        freeze(c, c['judgement'])

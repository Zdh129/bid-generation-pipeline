"""Independent R11 property projection and complete-source display boundaries."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import test_round10_sourceclaim_independent as independent_source
from test_sourceclaim_freeze_independent_round10 import freeze_case, freeze, save
from test_complete_declaration_display_round11 import make_complete_case
from judge_deviations import judge_one, load_corpus
from source_features import feature_claim_candidates, source_feature_receipt, replay_feature_claim
from bid_pipeline import _complete_declaration_display_binding
from project_sections import _complete_declaration_response_prefix, quote_data


FEATURES = [
    ('具有一键自动校准功能', '基线校准：一键自动校准'),
    ('自动设定波长', '波长设定：自动设定'),
    ('显示屏为触控屏', '4、大尺寸彩页触摸屏操作。'),
]


@pytest.fixture
def local_pages():
    helper = independent_source.IndependentSourceClaim()
    helper.setUp()
    yield helper
    helper.doCleanups()


@pytest.mark.parametrize('requirement,text', FEATURES)
def test_three_explicit_properties_keep_raw_names_and_canonical_body(local_pages, requirement, text):
    page = local_pages.page(text)
    row = judge_one({'id': 'independent-feature', 'device_seq': 91, 'device': '仪器', 'param_n': 1,
                     'star': False, 'text': requirement}, [page], [])
    assert row['verdict'] == '无偏离'
    assert row['offered_text'] == requirement
    proof = row['verified_source_claim']
    assert proof['protocol'] == 'explicit_source_feature_v1'
    assert proof['raw_quote'] == text == row['offered_source_text']
    assert page['text'][slice(*proof['source_span'])] == text
    for name in ('parent_context', 'following_boundary'):
        assert page['text'][slice(*proof[name]['span'])] == proof[name]['text']
    assert replay_feature_claim(requirement, [page], proof, requirement)


@pytest.mark.parametrize('requirement,text', FEATURES)
def test_property_factory_rejects_external_authority_or_changed_identity(local_pages, requirement, text):
    page = local_pages.page(text)
    candidate = feature_claim_candidates(requirement, page)[0]
    proof = source_feature_receipt(candidate)
    for change in [
        {'_local_source_page_receipt': str(page['_local_source_page_receipt'])},
        {'kind': 'brochure'}, {'device_seq': 92}, {'page': True}, {'page': 2},
        {'source_sha256': 'f' * 64}, {'source_column': False}, {'offered_column': 'required'},
        {'text': page['text'] + '\n只适用于其他型号'}, {'_projection_source_page': True},
    ]:
        altered = dict(page, **change)
        assert not feature_claim_candidates(requirement, altered), change
        assert not replay_feature_claim(requirement, [altered], proof, requirement), change
    bare = local_pages.page(text, trusted=False, approved=True,
        verified_source_claim=proof, _verified_source_feature_receipt=str(candidate['_verified_source_feature_receipt']))
    assert not feature_claim_candidates(requirement, bare)
    for change in [{'text': requirement + '，含选配'}, {'kind': 'brochure'}, {'device_seq': 92}]:
        assert source_feature_receipt(dict(candidate, **change)) is None
    page_path = Path(page['source_path'])
    page_path.write_bytes(page_path.read_bytes() + b'\nchanged original')
    assert not feature_claim_candidates(requirement, page)
    assert not replay_feature_claim(requirement, [page], proof, requirement)


@pytest.mark.parametrize('requirement,text', FEATURES)
def test_property_parent_and_field_scope_cannot_become_instrument_commitments(local_pages, requirement, text):
    for parent in ['可选配置：', '以下均不供货：', '其他型号：', '本页仅供参考：',
                   '以下均未配：', '本节无法提供：']:
        for middle in ['', '技术参数：\n']:
            row = local_pages.decide(requirement, parent + '\n' + middle + text)
            assert row['verdict'] not in {'无偏离', '正偏离'}, (parent, middle, row)
    for suffix in ['（选配）', '（仅供参考）', '，仅用于另一型号', '，不提供']:
        row = local_pages.decide(requirement, text.rstrip('。') + suffix)
        assert row['verdict'] not in {'无偏离', '正偏离'}, (suffix, row)


def test_independent_optional_accessory_paragraph_does_not_qualify_later_wavelength_field(local_pages):
    raw = '根据用户要求可选配样品架和试管架。\n测光方式：透射比\n波长设定：自动设定\n光源：卤钨灯'
    row = local_pages.decide('自动设定波长', raw)
    assert row['verdict'] == '无偏离'
    assert row['offered_source_text'] == '波长设定：自动设定'
    assert row['verified_source_claim']['parent_context']['text'].startswith('根据用户要求可选配')
    assert '光源' in row['verified_source_claim']['following_boundary']['text']


@pytest.mark.parametrize('requirement,positive,opposite', [
    ('具有一键自动校准功能', '基线校准：一键自动校准', '基线校准：手动校准'),
    ('自动设定波长', '波长设定：自动设定', '波长设定：手动设定'),
    ('显示屏为触控屏', '大尺寸彩页触摸屏操作。', '本机未配触摸屏。'),
])
def test_same_property_conflict_is_not_cherry_picked_from_one_or_multiple_confirmations(local_pages, requirement, positive, opposite):
    parameter = {'id': 'independent-conflict', 'device_seq': 91, 'device': '仪器',
                 'param_n': 1, 'star': False, 'text': requirement}
    single = local_pages.page(positive + '\n' + opposite)
    pages = [local_pages.page(positive), local_pages.page(opposite)]
    for corpus in [[single], pages]:
        assert not feature_claim_candidates(requirement, corpus[0], all_pages=corpus)
        row = judge_one(parameter, corpus, [])
        assert row['verdict'] not in {'无偏离', '正偏离'}
        assert 'verified_source_claim' not in row


def rewrite_case(case, requirement, raw, *, official_group=False, expected_verdict='无偏离'):
    supplier = case['supplier']; supplier.unlink()
    with pymupdf.open() as pdf:
        physical = pdf.new_page()
        physical.insert_text((40, 50), raw, fontname='china-s', fontsize=10)
        pdf.save(supplier)
    digest = hashlib.sha256(supplier.read_bytes()).hexdigest()
    supplier.with_name('official.pdf').write_bytes(supplier.read_bytes())
    source = {'file': 'official.pdf', 'page': 1, 'source_sha256': digest}
    param = {'id': 'fixture-field', 'device_seq': 91, 'device': '测试设备', 'param_n': 1,
        'n': 1, 'index': 1, 'text': requirement, 'star': False, 'sources': [source], 'needs_review': False}
    if official_group:
        param.update(child_explicit_number=True, child_number_raw='1.', group_path=[{
            'group_id': 'actual-official-group', 'group_kind': 'technical', 'first_child': True,
            'raw_text': '技术参数：', 'needs_review': False, 'sources': [source]}])
    save(case['work'] / 'att_corpus/eq91_confirm.json', {'seq': 91, 'file': supplier.name,
        'path': str(supplier), 'source_file': supplier.name, 'source_sha256': digest, 'kind': 'confirm',
        'page_texts': [{'page': 1, 'text': raw, 'source': 'recognition_import',
                      'verification_status': 'auto_passed', 'needs_review': False}]})
    row = judge_one(param, load_corpus(case['work'] / 'att_corpus')[91], [])
    assert row['verdict'] == expected_verdict
    save(case['work'] / 'requirements.json', {'devices': [{'seq': 91, 'name': '测试设备'}],
        'tech_params': [param], 'star_clauses': [], 'counts': {'tech_params': 1}})
    save(case['work'] / 'devices.json', [{'seq': 91, 'name': '测试设备', 'params': [param]}])
    save(case['work'] / 'deviation_judgements.json', {'judgements': [row]})
    case['judgement'] = row
    return param


@pytest.mark.parametrize('requirement,text', FEATURES)
def test_real_freeze_locally_replays_feature_proof(freeze_case, requirement, text):
    rewrite_case(freeze_case, requirement, text)
    row = deepcopy(freeze_case['judgement'])
    row['source_claim_replay'] = {'approved': True, 'provider': 'external'}
    effective = freeze(freeze_case, row)['clauses'][0]['effective']
    assert effective['offered_text'] == requirement
    assert effective['offered_source_text'] == text
    assert effective['source_claim_replay']['protocol'] == 'local_source_claim_replay_v1'
    assert effective['source_claim_replay']['body_sha256'] == hashlib.sha256(requirement.encode()).hexdigest()


@pytest.mark.parametrize('mutation', ['property', 'rule', 'parent', 'following', 'raw_quote', 'kind', 'body'])
def test_freeze_rejects_edited_feature_projections_even_if_all_mounted_proofs_match(freeze_case, mutation):
    requirement, text = FEATURES[1]
    rewrite_case(freeze_case, requirement, '技术参数：\n' + text + '\n光源：卤钨灯')
    row = deepcopy(freeze_case['judgement'])
    proof = deepcopy(row['verified_source_claim'])
    if mutation == 'property': proof['property']['object'] = 'temperature_setting'
    elif mutation == 'rule': proof['rule'] = 'instrument_touchscreen_operation'
    elif mutation == 'parent': proof['parent_context']['text'] = '可选配置：\n'
    elif mutation == 'following': proof['following_boundary']['text'] = '仅用于其他型号'
    elif mutation == 'raw_quote': proof['raw_quote'] = '温度设定：自动设定'
    elif mutation == 'kind': proof['kind'] = 'brochure'
    elif mutation == 'body': proof['claimed_body'] = '自动设定温度'
    row['verified_source_claim'] = deepcopy(proof)
    for item in row['evidence'] + row['offered_components']:
        if item.get('verified_source_claim'):
            item['verified_source_claim'] = deepcopy(proof)
    row['source_claim_replay'] = {'approved': True}
    with pytest.raises(ValueError):
        freeze(freeze_case, row)


def test_complete_binding_requires_actual_official_group_and_complete_body(tmp_path):
    parameter, judgement, page = make_complete_case(tmp_path)
    proof = _complete_declaration_display_binding(parameter, judgement, [page])
    assert proof
    judgement['source_display_binding'] = proof
    body = judgement['offered_text']; prefix = '技术参数：1. '
    assert _complete_declaration_response_prefix(parameter, judgement, body, prefix, 0)[0] == prefix
    for change in ['pending', 'conflict', 'no_proof', 'body', 'source', 'bad_span', 'official_sha',
                   'no_group', 'unreviewed_group', 'plain_child', 'invented_prefix', 'split']:
        p, j = deepcopy(parameter), deepcopy(judgement); actual_body, actual_prefix, part = body, prefix, 0
        if change == 'pending': j['verdict'] = '无证据待确认'
        elif change == 'conflict': j['source_conflict'] = True
        elif change == 'no_proof': j.pop('source_display_binding')
        elif change == 'body': actual_body += '，未提供'
        elif change == 'source': j['evidence'][0]['source_sha256'] = '0' * 64
        elif change == 'bad_span': j['source_display_binding']['source_span'][0] += 1
        elif change == 'official_sha': p['group_path'][0]['sources'] = [dict(p['sources'][0], source_sha256='0' * 64)]
        elif change == 'no_group': p['group_path'] = []
        elif change == 'unreviewed_group': p['group_path'][0]['needs_review'] = True
        elif change == 'plain_child': p['group_path'][0]['first_child'] = False
        elif change == 'invented_prefix': actual_prefix = '参数全部优于要求：1. '
        elif change == 'split': part = 1
        assert _complete_declaration_response_prefix(p, j, actual_body, actual_prefix, part) == ('', None), change


def test_freeze_discards_external_display_binding_and_rebuilds_actual_declaration(freeze_case):
    text = '双层门结构，内门采用钢化玻璃，外门采用磁性胶条。'
    parameter = rewrite_case(freeze_case, text, '技术参数：\n1.' + text + '\n2.强制对流方式。', official_group=True)
    row = deepcopy(freeze_case['judgement'])
    row['source_display_binding'] = {'approved': True, 'body': '外来投影', 'protocol': 'provider'}
    model = freeze(freeze_case, row)
    effective = model['clauses'][0]['effective']
    binding = effective['source_display_binding']
    assert binding['protocol'] == 'complete_source_declaration_for_display_v1'
    assert binding['body'] == text and binding['source_body_raw'] == text
    assert effective['offered_text'] == row['offered_text'] == text
    assert effective['offered_source_text'] == row['offered_source_text']
    assert binding['raw_quote'] == '1.' + text
    assert binding['parent_context']['text'] == '技术参数：\n'
    assert '2.强制对流' in binding['following_boundary']['text']
    assert _complete_declaration_response_prefix(parameter, effective, text, '技术参数：1. ', 0)[0] == '技术参数：1. '


def test_nonclaim_unknown_official_id_is_a_controlled_freeze_rejection(freeze_case):
    text = '双层门结构，内门采用钢化玻璃，外门采用磁性胶条。'
    rewrite_case(freeze_case, text, '技术参数：\n1.' + text + '\n2.强制对流方式。', official_group=True)
    row = deepcopy(freeze_case['judgement'])
    assert not row.get('verified_source_claim')
    row['id'] = 'unknown-official-requirement'
    with pytest.raises(ValueError):
        freeze(freeze_case, row)

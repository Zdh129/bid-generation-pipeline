"""Independent semantic-source membership and real-freeze projection guards."""
from copy import deepcopy
import hashlib
import json

import pymupdf
import pytest

from test_feature_binding_independent_round11 import local_pages, rewrite_case
from test_sourceclaim_freeze_independent_round10 import freeze_case, freeze, save
from test_field_projection_independent_round12 import HEADER, ROW
from judge_deviations import judge_one, load_corpus
from source_field_projection import build_field_projection, field_projection_receipt
from technical_response import format_source_response


def parameter(text):
    return {'id': 'independent-projection', 'device_seq': 91, 'device': '仪器', 'param_n': 1,
            'text': text, 'star': False, 'needs_review': False}


def mount_projection(row, candidate):
    row = deepcopy(row); proof = field_projection_receipt(candidate)
    evidence = {key: candidate.get(key) for key in ['file','page','kind','source','source_sha256','source_file','source_path']}
    evidence.update(snippet=proof['raw_quote'], verified_source_claim=deepcopy(proof),
                    source_span=proof['source_span'], source_span_basis='physical_source_page_text')
    row.update(verified_source_claim=deepcopy(proof), offered_source_text=proof['raw_quote'],
        offered_text=format_source_response(row['req_text'], candidate['text'])[0],
        evidence=[evidence] + row['evidence'],
        offered_components=[{**evidence, 'text': evidence['snippet']}] + row['offered_components'],
        display_field_projection={'approved': True, 'semantic_verdict_unchanged': row['verdict']},
        source_claim_replay={'approved': True})
    return row


def add_alternative(case, text):
    path = case['supplier'].with_name('alternate-model.pdf')
    with pymupdf.open() as pdf:
        physical = pdf.new_page(); physical.insert_text((40,50), text, fontname='china-s', fontsize=8)
        pdf.save(path)
    save(case['work'] / 'att_corpus/eq91_brochure.json', {'seq': 91, 'file': path.name, 'path': str(path),
        'source_file': path.name, 'source_sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'kind': 'brochure',
        'page_texts': [{'page': 1, 'text': text, 'source': 'recognition_import',
                       'verification_status': 'auto_passed', 'needs_review': False}]})
    return next(page for page in load_corpus(case['work'] / 'att_corpus')[91] if page['kind'] == 'brochure')


def test_late_display_does_not_replace_confirmed_actual_with_uncited_alternative_model(local_pages):
    req = parameter('控温范围：-10℃—70℃')
    primary = local_pages.page('设备型号：PRIMARY-80\n控温范围：-20~80℃')
    alternate = local_pages.page(HEADER + '\n' + ROW, kind='brochure')
    semantic = judge_one(req, [primary, alternate], [], allow_field_display=False)
    assert semantic['verdict'] not in {'无证据待确认', '待确认'}
    assert all(e['source_file'] != alternate['source_file'] for e in semantic['evidence'])
    actual = judge_one(req, [primary, alternate], [])
    assert actual['offered_text'] == semantic['offered_text']
    assert actual['offered_source_text'] == semantic['offered_source_text']
    assert not actual.get('verified_source_claim')


def test_freeze_refuses_even_legitimate_local_projection_from_uncited_alternate_source(freeze_case):
    req = '控温范围：-20℃—80℃'
    rewrite_case(freeze_case, req, '设备型号：PRIMARY-80\n控温范围：-20~80℃')
    alternate = add_alternative(freeze_case, HEADER + '\n' + ROW)
    semantic = judge_one(parameter(req), load_corpus(freeze_case['work'] / 'att_corpus')[91], [], allow_field_display=False)
    assert all(e['source_file'] != alternate['source_file'] for e in semantic['evidence'])
    candidate = build_field_projection(req, alternate)
    row = mount_projection(freeze_case['judgement'], candidate)
    with pytest.raises(ValueError): freeze(freeze_case, row)


def test_pending_semantics_cannot_be_upgraded_by_a_locally_valid_display_only_proof(freeze_case):
    raw = '设备型号：M-150\n★核心容量:150L\n★控温范围:0～50℃'
    p = rewrite_case(freeze_case, '核心容量:不小于150L', raw)
    p['text'] += '；具有远程报警功能'
    save(freeze_case['work'] / 'requirements.json', {'devices': [{'seq':91,'name':'测试设备'}],
        'tech_params':[p], 'star_clauses':[], 'counts':{'tech_params':1}})
    save(freeze_case['work'] / 'devices.json', [{'seq':91,'name':'测试设备','params':[p]}])
    pages = load_corpus(freeze_case['work'] / 'att_corpus')[91]
    row = judge_one(p, pages, [], allow_field_display=False)
    assert row['verdict'] == '无证据待确认'
    assert not judge_one(p, pages, []).get('verified_source_claim')
    candidate = build_field_projection(p, pages[0]); assert candidate
    row.update(verdict='无偏离', needs_project_confirmation=False)
    row = mount_projection(row, candidate)
    with pytest.raises(ValueError): freeze(freeze_case, row)


def test_real_freeze_valid_projection_preserves_prior_verdict_and_actual_value(freeze_case):
    raw = '设备型号：M-150\n★核心容量:150L\n★控温范围:0～50℃'
    parameter = rewrite_case(freeze_case, '核心容量:不小于150L', raw)
    row = freeze_case['judgement']
    proof = row['verified_source_claim']
    assert proof['semantic_approval'] is False
    assert proof['protocol'] == 'supported_response_normalization_v1'
    assert proof['rule'] == 'same_literal_boundary_display'
    assert proof['semantic_graph']['source_value_literal'] == '150'
    assert proof['semantic_graph']['source_unit_literal'] == 'L'
    assert proof['semantic_graph']['target_value_literal'] == '150'
    assert proof['semantic_graph']['target_relation'] == '>='
    assert '设备型号：M-150' in proof['parent_context']['text']
    # The new outer display proof binds the complete physical declaration.
    # Independently rebuild the old field projection rather than pretending
    # the outer schema contains an inner field-parser receipt.
    pages = load_corpus(freeze_case['work'] / 'att_corpus')[91]
    original = field_projection_receipt(build_field_projection(parameter, pages[0]))
    assert original['source_model_context']['raw_text'] == '设备型号：M-150'
    assert original['claimed_body'] == original['raw_quote'] == proof['raw_quote'] == '核心容量:150L'
    model = freeze(freeze_case); actual = model['clauses'][0]['effective']
    assert actual['verdict'] == '无偏离'
    assert actual['offered_text'] == '核心容量:不小于150L'
    assert actual['offered_source_text'] == '核心容量:150L'
    assert actual['verified_source_claim'] == proof
    assert actual['source_claim_replay']['protocol'] == 'local_source_claim_replay_v1'


@pytest.mark.parametrize('change', ['body','parts','model','source_page','source_quote','semantic_approval'])
def test_freeze_rejects_modified_display_proof_even_if_all_mounts_are_consistent(freeze_case, change):
    raw = '设备型号：M-150\n★核心容量:150L\n★控温范围:0～50℃'
    rewrite_case(freeze_case, '核心容量:不小于150L', raw)
    row = deepcopy(freeze_case['judgement']); proof = deepcopy(row['verified_source_claim'])
    if change == 'body': proof['claimed_body'] = '核心容量:200L'
    elif change == 'parts': proof['parts'][1]['raw_text'] = '200L'
    elif change == 'model':
        proof['parent_context']['text'] = proof['parent_context']['text'].replace('M-150', 'ANOTHER-200')
        proof['parent_context']['text_sha256'] = hashlib.sha256(proof['parent_context']['text'].encode()).hexdigest()
    elif change == 'source_page': proof['page'] = 2
    elif change == 'source_quote': proof['raw_quote'] = '核心容量:200L'
    else: proof['semantic_approval'] = True
    row['verified_source_claim'] = deepcopy(proof)
    for e in row['evidence'] + row['offered_components']:
        if e.get('verified_source_claim'): e['verified_source_claim'] = deepcopy(proof)
    row['source_claim_replay'] = {'approved': True}
    with pytest.raises(ValueError): freeze(freeze_case, row)

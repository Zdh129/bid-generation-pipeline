"""Independent real-freeze cases for the global machine-positive boundary."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pymupdf
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools')]
import bid_pipeline
import judge_deviations


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def make_case(tmp_path, requirement, raw):
    root = tmp_path / 'project'; work = root / 'work'; package = root / 'package'
    work.mkdir(parents=True); package.mkdir()
    source = package / 'supplier.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 50), raw, fontname='china-s', fontsize=10)
        doc.save(source)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    (package / 'official.pdf').write_bytes(source.read_bytes())
    official = [{'file': 'official.pdf', 'page': 1, 'source_sha256': digest}]
    parameter = {'id': 'independent-global-boundary', 'device_seq': 91, 'device': '测试设备',
        'param_n': 1, 'n': 1, 'index': 1, 'text': requirement, 'star': False, 'sources': official,
        'needs_review': False}
    save(work / 'att_corpus/eq91_confirm.json', {'seq': 91, 'file': source.name,
        'path': str(source), 'source_file': source.name, 'source_sha256': digest, 'kind': 'confirm',
        'page_texts': [{'page': 1, 'text': raw, 'source': 'recognition_import',
            'verification_status': 'auto_passed', 'needs_review': False}]})
    pages = judge_deviations.load_corpus(work / 'att_corpus')[91]
    row = judge_deviations.judge_one(parameter, pages, [])
    save(work / 'requirements.json', {'devices': [{'seq': 91, 'name': '测试设备'}],
        'tech_params': [parameter], 'star_clauses': [], 'counts': {'tech_params': 1}})
    save(work / 'devices.json', [{'seq': 91, 'name': '测试设备', 'params': [parameter]}])
    save(work / 'r9/brand_model_r9.json', {'91': {'brand': 'fixture', 'model': 'QA-GLOBAL'}})
    return {'root': root, 'work': work, 'paths': {'package_root': str(package),
        'attachments_dir': str(package)}, 'project': {'deviation_policy': {'positive_as_no_deviation': True}},
        'judgement': row, 'parameter': parameter, 'source': source, 'pages': pages}


def freeze(case, row=None):
    save(case['work'] / 'deviation_judgements.json', {'judgements': [row or case['judgement']]})
    return bid_pipeline.freeze_model(case['root'], case['work'], case['paths'], case['project'],
        input_fingerprint='a' * 64)


def remove_all_claims(row):
    for key in list(row):
        if key.startswith('verified_') or key in {'source_claim_replay', 'source_display_binding'}:
            row.pop(key)
    for item in row.get('evidence', []) + row.get('offered_components', []):
        for key in list(item):
            if key.startswith('verified_'):
                item.pop(key)
    return row


ORDINARY = '双层门结构，内门采用钢化玻璃，外门采用磁性胶条。'


def test_ordinary_machine_source_is_accepted_without_an_invented_typed_route(tmp_path):
    c = make_case(tmp_path, ORDINARY, '投标型号：QA-GLOBAL\n1、' + ORDINARY + '\n2、其他参数：明确')
    assert c['judgement']['verdict'] == '无偏离'
    assert not c['judgement'].get('verified_source_claim')
    effective = freeze(c)['clauses'][0]['effective']
    assert effective['offered_text'] == c['judgement']['offered_text']
    assert effective['offered_source_text'] == c['judgement']['offered_source_text']
    assert effective['machine_positive_authorization']['protocol'] == 'local_machine_positive_authorization_v1'


@pytest.mark.parametrize('claim', ['无偏离', '正偏离', '响应'])
def test_unknown_ordinary_request_cannot_be_fabricated_after_all_proofs_are_deleted(tmp_path, claim):
    req = '具有虹膜识别和远程故障诊断功能'
    c = make_case(tmp_path, req, '投标型号：QA-GLOBAL\n1、设备说明：配备纸质说明书。\n2、其他参数：明确')
    assert c['judgement']['verdict'] not in {'无偏离', '正偏离', '响应'}
    assert not c['judgement'].get('verified_source_claim')
    fake = remove_all_claims(deepcopy(c['judgement']))
    fake.update(verdict=claim, offered_text=req, offered_source_text='配备纸质说明书。',
        source_conflict=False, needs_project_confirmation=False)
    fake['machine_positive_authorization'] = {'protocol': 'local_machine_positive_authorization_v1',
        'mode': 'validated_local_source_result', 'approved': True}
    fake['reviewed_decision'] = {'status': 'approved', 'verdict': claim, 'reviewed_by': 'API'}
    fake['review_application'] = {'applied': True}
    with pytest.raises(ValueError):
        freeze(c, fake)


@pytest.mark.parametrize('mutation', ['body', 'raw', 'snippet', 'source_sha', 'source_page',
    'extra_evidence', 'evidence_order', 'component', 'conflict', 'confirmation'])
def test_ordinary_positive_preserves_the_entire_current_source_and_body(tmp_path, mutation):
    c = make_case(tmp_path, ORDINARY, '投标型号：QA-GLOBAL\n1、' + ORDINARY + '\n2、其他参数：明确')
    assert c['judgement']['verdict'] == '无偏离' and c['judgement']['evidence']
    row = deepcopy(c['judgement'])
    if mutation == 'body': row['offered_text'] += '，另含远程功能'
    elif mutation == 'raw': row['offered_source_text'] = ORDINARY + '另有配件'
    elif mutation == 'snippet': row['evidence'][0]['snippet'] += '，附加保证'
    elif mutation == 'source_sha': row['evidence'][0]['source_sha256'] = '0' * 64
    elif mutation == 'source_page': row['evidence'][0]['page'] = True
    elif mutation == 'extra_evidence': row['evidence'].append(deepcopy(row['evidence'][0]))
    elif mutation == 'evidence_order':
        item = deepcopy(row['evidence'][0]); item['snippet'] = '设备说明'
        row['evidence'].insert(0, item)
    elif mutation == 'component': row['offered_components'][0]['text'] += '，外来功能'
    elif mutation == 'conflict': row['source_conflict'] = True
    elif mutation == 'confirmation': row['needs_project_confirmation'] = True
    with pytest.raises(ValueError):
        freeze(c, row)


def add_review(case, row, verdict='无偏离'):
    review = {'id': row['id'], 'device_seq': row['device_seq'], 'req_text': row['req_text'],
        'verdict': verdict, 'status': 'approved', 'reviewed_by': '独立本地复核',
        'reviewed_at': '2026-11-30', 'reason': '仅复核结论，不授权新正文',
        'evidence': deepcopy(row['evidence'])}
    save(case['work'] / 'reviewed_decisions.json', {'decisions': [review]})
    return review


def test_real_source_bound_review_can_override_only_the_verdict(tmp_path):
    c = make_case(tmp_path, '容积≥100L', '投标型号：QA-GLOBAL\n1、容积80L\n2、其他参数：明确')
    assert c['judgement']['verdict'] == '负偏离'
    add_review(c, c['judgement'])
    actual = freeze(c)['clauses'][0]['effective']
    assert actual['verdict'] == '无偏离'
    assert actual['offered_text'] == c['judgement']['offered_text']
    assert actual['offered_source_text'] == c['judgement']['offered_source_text']
    assert actual['reviewed_decision']['reason'] == '仅复核结论，不授权新正文'
    assert actual['machine_positive_authorization']['mode'] == 'local_review_verdict_only_with_current_source_body'


@pytest.mark.parametrize('mutation', ['body', 'raw', 'source', 'extra_evidence', 'empty_body'])
def test_genuine_review_of_a_verdict_does_not_authorize_provider_text(tmp_path, mutation):
    c = make_case(tmp_path, '容积≥100L', '投标型号：QA-GLOBAL\n1、容积80L\n2、其他参数：明确')
    assert c['judgement']['verdict'] == '负偏离'
    row = deepcopy(c['judgement'])
    if mutation == 'body': row['offered_text'] = '容积100L'
    elif mutation == 'raw': row['offered_source_text'] = '容积100L'
    elif mutation == 'source': row['evidence'][0]['snippet'] = '容积100L'
    elif mutation == 'extra_evidence': row['evidence'].append(deepcopy(row['evidence'][0]))
    elif mutation == 'empty_body': row['offered_text'] = ''
    add_review(c, row)
    with pytest.raises(ValueError):
        freeze(c, row)


@pytest.mark.parametrize('mutation', ['id', 'device_bool', 'star_int', 'parameter_bool', 'requirement', 'duplicate'])
def test_source_authority_does_not_replace_official_row_identity(tmp_path, mutation):
    c = make_case(tmp_path, ORDINARY, '投标型号：QA-GLOBAL\n1、' + ORDINARY + '\n2、其他参数：明确')
    row = deepcopy(c['judgement'])
    if mutation == 'id': row['id'] = 'foreign-id'
    elif mutation == 'device_bool': row['device_seq'] = True
    elif mutation == 'star_int': row['star'] = 0
    elif mutation == 'parameter_bool': row['param_n'] = True
    elif mutation == 'requirement': row['req_text'] += '外来功能'
    elif mutation == 'duplicate':
        save(c['work'] / 'deviation_judgements.json', {'judgements': [row, deepcopy(row)]})
        with pytest.raises(ValueError):
            bid_pipeline.freeze_model(c['root'], c['work'], c['paths'], c['project'], input_fingerprint='a' * 64)
        return
    with pytest.raises(ValueError):
        freeze(c, row)


@pytest.mark.parametrize('source_phase', [False, True])
def test_global_gate_keeps_both_replayed_complete_point_and_bound_display(tmp_path, source_phase):
    source_body = '配备滤波器磁环，具有紫外灭菌功能；温度.转速可编程段数30段。'
    requirement = source_body.replace('30段', '≥30段')
    c = make_case(tmp_path, requirement,
        '投标型号：QA-GLOBAL\n5、' + source_body + '\n6、其他参数：明确')
    row = judge_deviations.judge_one(c['parameter'], c['pages'], [],
        allow_complete_bound_display=not source_phase)
    assert row['verdict'] == '无偏离'
    proof = row['verified_source_claim']
    if source_phase:
        assert proof['protocol'] == 'complete_statement_same_literal_scalar_v1'
        assert row['offered_text'] == source_body
    else:
        assert proof['protocol'] == 'bound_complete_frame_display_v1'
        assert row['offered_text'] == requirement
        assert proof['base_source_claim']['claimed_body'] == source_body
    actual = freeze(c, row)['clauses'][0]['effective']
    assert actual['offered_text'] == row['offered_text']
    assert actual['offered_source_text'] == row['offered_source_text']
    assert actual['verified_source_claim'] == proof
    assert actual['machine_positive_authorization']['protocol'] == 'local_machine_positive_authorization_v1'


def test_external_review_control_cannot_block_the_real_project_expression_policy(tmp_path):
    c = make_case(tmp_path, '容积≥100L', '投标型号：QA-GLOBAL\n1、容积150L\n2、其他参数：明确')
    row = deepcopy(c['judgement'])
    assert row['verdict'] == '正偏离'
    row['reviewed_decision'] = {'status': 'approved', 'verdict': '正偏离', 'reviewed_by': 'API'}
    row['review_application'] = {'applied': True}
    row['deviation_policy_applied'] = {'applied': False}
    actual = freeze(c, row)['clauses'][0]['effective']
    assert actual['verdict'] == '无偏离'
    assert actual['offered_text'] == c['judgement']['offered_text']
    assert actual['offered_source_text'] == c['judgement']['offered_source_text']
    assert '150' in actual['offered_text']
    assert 'reviewed_decision' not in actual
    assert actual['deviation_policy_applied']['applied'] is True

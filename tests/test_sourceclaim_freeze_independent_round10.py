"""Independent complete SourceClaim replay at the real model-freeze boundary."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from bid_pipeline import freeze_model
from judge_deviations import judge_one, load_corpus


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False))


@pytest.fixture
def freeze_case(tmp_path):
    root = tmp_path / 'project'; work = root / 'work'; package = root / 'package'
    package.mkdir(parents=True); work.mkdir()
    requirement = '胶带取样器1套（5组）'
    text = '设备名称：测试设备\n1、夹具名称及数量：胶带取样器1套（5组）；'
    supplier = package / 'supplier.pdf'
    with pymupdf.open() as pdf:
        page = pdf.new_page(); page.insert_text((40, 50), text, fontname='china-s', fontsize=10)
        pdf.save(supplier)
    digest = hashlib.sha256(supplier.read_bytes()).hexdigest()
    official = package / 'official.pdf'; official.write_bytes(supplier.read_bytes())
    sources = [{'file': 'official.pdf', 'page': 1, 'source_sha256': digest}]
    parameter = {'id': 'fixture-field', 'device_seq': 91, 'device': '测试设备',
        'param_n': 1, 'index': 1, 'text': requirement, 'star': False, 'sources': sources}
    save(work / 'att_corpus/eq91_confirm.json', {'seq': 91, 'file': supplier.name,
        'path': str(supplier), 'source_file': supplier.name, 'source_sha256': digest,
        'kind': 'confirm', 'page_texts': [{'page': 1, 'text': text, 'source': 'recognition_import',
        'verification_status': 'auto_passed', 'needs_review': False}]})
    judgement = judge_one(parameter, load_corpus(work / 'att_corpus')[91], [])
    assert judgement['verdict'] == '无偏离' and judgement.get('verified_source_claim')
    save(work / 'requirements.json', {'devices': [{'seq': 91, 'name': '测试设备'}],
         'tech_params': [parameter], 'star_clauses': [], 'counts': {'tech_params': 1}})
    save(work / 'devices.json', [{'seq': 91, 'name': '测试设备', 'params': [{'n': 1,
         'index': 1, 'text': requirement, 'star': False, 'sources': sources}]}])
    save(work / 'r9/brand_model_r9.json', {'91': {'brand': 'fixture', 'model': 'fixture'}})
    save(work / 'deviation_judgements.json', {'judgements': [judgement]})
    return {'root': root, 'work': work, 'paths': {'package_root': str(package),
            'attachments_dir': str(package)}, 'project': {'deviation_policy': {'positive_as_no_deviation': True}},
            'judgement': judgement, 'supplier': supplier}


def freeze(case, judgement=None):
    if judgement is not None:
        save(case['work'] / 'deviation_judgements.json', {'judgements': [judgement]})
    return freeze_model(case['root'], case['work'], case['paths'], case['project'], input_fingerprint='a' * 64)


def test_real_freeze_recomputes_local_replay_without_trusting_caller_flag(freeze_case):
    raw = deepcopy(freeze_case['judgement']); raw['source_claim_replay'] = {'approved': True, 'protocol': 'provider'}
    model = freeze(freeze_case, raw); effective = model['clauses'][0]['effective']
    proof = effective['source_claim_replay']
    assert proof['protocol'] == 'local_source_claim_replay_v1'
    assert proof['body_sha256'] == hashlib.sha256(effective['offered_text'].encode()).hexdigest()
    assert effective['offered_source_text'] == freeze_case['judgement']['verified_source_claim']['raw_quote']


@pytest.mark.parametrize('mutation', ['evidence_page', 'evidence_file', 'evidence_source_file',
    'evidence_source_path', 'evidence_source_sha', 'evidence_kind', 'evidence_quote', 'evidence_span',
    'component_page', 'component_text', 'top_body', 'proof_body', 'proof_span', 'proof_extra_approval',
    'requirement_text', 'device', 'missing_evidence_proof', 'pending', 'conflict'])
def test_freeze_rejects_detached_or_edited_claims_even_when_caller_approves(freeze_case, mutation):
    row = deepcopy(freeze_case['judgement']); row['source_claim_replay'] = {'approved': True}
    evidence = next(e for e in row['evidence'] if e.get('verified_source_claim'))
    if mutation == 'evidence_page': evidence['page'] = 2
    elif mutation == 'evidence_file': evidence['file'] = 'another.pdf'
    elif mutation == 'evidence_source_file': evidence['source_file'] = 'another.pdf'
    elif mutation == 'evidence_source_path': evidence['source_path'] = str(freeze_case['supplier'].with_name('official.pdf'))
    elif mutation == 'evidence_source_sha': evidence['source_sha256'] = '0' * 64
    elif mutation == 'evidence_kind': evidence['kind'] = 'brochure'
    elif mutation == 'evidence_quote': evidence['snippet'] = evidence['snippet'].replace('5', '6')
    elif mutation == 'evidence_span': evidence['source_span'][0] += 1
    elif mutation == 'component_page': row['offered_components'][0]['page'] = 2
    elif mutation == 'component_text': row['offered_components'][0]['text'] = '胶带取样器2套'
    elif mutation == 'top_body': row['offered_text'] = '胶带取样器1套（6组）'
    elif mutation == 'proof_body': row['verified_source_claim']['claimed_body'] = '胶带取样器1套（6组）'
    elif mutation == 'proof_span': evidence['verified_source_claim']['value_span'][0] += 1
    elif mutation == 'proof_extra_approval': evidence['verified_source_claim']['approved'] = True
    elif mutation == 'requirement_text': row['req_text'] = '胶带取样器1套（6组）'
    elif mutation == 'device': row['device_seq'] = 92
    elif mutation == 'missing_evidence_proof':
        for item in row['evidence']: item.pop('verified_source_claim', None)
    elif mutation == 'pending': row['verdict'] = '无证据待确认'
    elif mutation == 'conflict': row['source_conflict'] = True
    with pytest.raises(ValueError):
        freeze(freeze_case, row)


def test_freeze_rejects_actual_original_bytes_changed_after_local_claim(freeze_case):
    path = freeze_case['supplier']; path.write_bytes(path.read_bytes() + b'\nchanged original\n')
    with pytest.raises(ValueError):
        freeze(freeze_case)

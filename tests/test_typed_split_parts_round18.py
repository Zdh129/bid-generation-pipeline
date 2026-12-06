from copy import deepcopy
import importlib.util
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT.parent
STAGE = ROOT / 'tools'
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT / 'tools')]
from test_feature_binding_independent_round11 import local_pages
from supported_normalization import normalize_supported_result
from display_responses import validate_segments

spec = importlib.util.spec_from_file_location('R17_typed_split_parts', STAGE / 'typed_split_parts.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)

FUNCTIONS = '附加功能：数显限温器，传感器偏差修正，温度过冲自整定，内部参数锁定，断电参数记忆'
SOURCE = FUNCTIONS.replace('断电参数记忆', '断电参数\n记忆') + '内容积：230L。'
PIECES = [FUNCTIONS, '内容积：≥230L。']


def case(local_pages, source=SOURCE, pieces=None):
    pieces = pieces or PIECES
    req = {'id': 'fixture-complete-function-capacity', 'device_seq': 91, 'text': ''.join(pieces)}
    page = local_pages.page('型号：MODEL-A\n12、' + source + '\n13、电源：AC220V/50Hz。')
    identity = {k: page[k] for k in ('file', 'page', 'kind', 'source_file', 'source_path', 'source_sha256')}
    old = dict(id=req['id'], device_seq=91, req_text=req['text'], verdict='无偏离',
               offered_text=source, offered_source_text=source, source_conflict=False,
               needs_project_confirmation=False, evidence=[dict(identity, snippet=source)])
    row = normalize_supported_result(req, [page], old)
    return req, page, row


def test_closed_full_parent_splits_five_functions_and_exact_capacity_without_memory_label(local_pages):
    req, page, row = case(local_pages)
    before = deepcopy(row)
    segments = h.build_typed_split_segments(req, row, PIECES, [page])
    assert segments and len(segments) == 2
    assert segments[0]['offered_text'] == FUNCTIONS
    assert segments[0]['offered_source_text'] == SOURCE[:SOURCE.index('内容积')]
    assert segments[1]['offered_text'] == '内容积：230L。'
    assert segments[1]['offered_source_text'] == '内容积：230L。'
    assert '记忆内容积' not in segments[1]['offered_text']
    assert all(s['verdict'] == s['semantic_verdict'] == row['verdict'] for s in segments)
    proof = segments[0]['typed_split_binding']
    assert proof['source_function_AND'][-1] == '断电参数记忆'
    assert proof['function_atom_parts'][-1]['raw_text'] == '断电参数\n记忆'
    assert proof['complete_parent_raw_quote'] == SOURCE
    for segment in segments:
        binding = segment['typed_split_binding']
        assert page['text'][slice(*binding['child_source_span'])] == binding['child_raw_quote']
    assert row == before
    validate_segments({**row, 'display_segments': segments})
    assert h.replay_typed_split_segments(req, row, PIECES, [page], segments)


@pytest.mark.parametrize('changed', [
    {'verdict': '无证据待确认'}, {'verdict': '负偏离'}, {'source_conflict': True},
    {'needs_project_confirmation': True}, {'needs_review': True}, {'evidence': []},
    {'offered_text': '自行改写'}, {'offered_source_text': '自行改写'}, {'verified_source_claim': {}},
])
def test_no_pending_upgrade_or_uncited_or_detached_parent_claim(local_pages, changed):
    req, page, row = case(local_pages)
    assert h.build_typed_split_segments(req, {**row, **changed}, PIECES, [page]) is None


@pytest.mark.parametrize('pieces', [
    [FUNCTIONS.replace('断电参数记忆', ''), '内容积：≥230L。'],
    [FUNCTIONS + '内容积：', '≥230L。'],
    [FUNCTIONS[:-2], '记忆内容积：≥230L。'],
    [FUNCTIONS, '内容积：≥200L。'], [FUNCTIONS, '内容积：≥230l。'],
    [FUNCTIONS, '内容积：>230L。'], [FUNCTIONS, '内容积：≤230L。'],
    [FUNCTIONS, '内容积：≥230L。', ''],
])
def test_full_AND_exact_two_piece_boundary_and_literals_are_mandatory(local_pages, pieces):
    req, page, row = case(local_pages)
    assert h.build_typed_split_segments(req, row, pieces, [page]) is None


@pytest.mark.parametrize('source', [
    SOURCE.replace('内部参数锁定，', ''), SOURCE.replace('断电参数\n记忆', '断电参数'),
    SOURCE.replace('230L', '240L'), SOURCE.replace('230L', '230l'),
    SOURCE + '仅适用于样品A。', SOURCE + '（选配）',
])
def test_invalid_source_cannot_be_repaired_using_requirement_words(local_pages, source):
    req, page, row = case(local_pages, source)
    assert h.build_typed_split_segments(req, row, PIECES, [page]) is None


def test_runtime_source_authority_stale_file_and_proof_types_fail_closed(local_pages):
    req, page, row = case(local_pages)
    segments = h.build_typed_split_segments(req, row, PIECES, [page])
    for changed in [dict(page, text=page['text'] + '\n选配'),
                    dict(page, _local_source_page_receipt=str(page['_local_source_page_receipt'])),
                    dict(page, source_column='offered'), dict(page, device_seq=True)]:
        assert not h.replay_typed_split_segments(req, row, PIECES, [changed], segments)
    assert not h.replay_typed_split_segments(req, row, PIECES, [page, page], segments)
    for field in ['parent_source_claim_sha256', 'function_atom_parts', 'child_raw_quote', 'child_source_span']:
        forged = deepcopy(segments)
        forged[0]['typed_split_binding'][field] = 'forged'
        assert not h.replay_typed_split_segments(req, row, PIECES, [page], forged)
    forged = deepcopy(segments); forged[0]['typed_split_binding']['semantic_approval'] = 0
    assert not h.replay_typed_split_segments(req, row, PIECES, [page], forged)
    forged = deepcopy(segments); forged[0]['span'][0] = False
    assert not h.replay_typed_split_segments(req, row, PIECES, [page], forged)
    forged = deepcopy(row); forged['verified_source_claim']['semantic_approval'] = 0
    assert not h.build_typed_split_segments(req, forged, PIECES, [page])
    forged = deepcopy(row); forged['evidence'][0]['snippet'] += '换句'
    assert not h.build_typed_split_segments(req, forged, PIECES, [page])
    forged = deepcopy(row); forged['evidence'][0]['page'] = True
    assert not h.build_typed_split_segments(req, forged, PIECES, [page])
    p = Path(page['source_path']); p.write_bytes(p.read_bytes() + b'\nstale')
    assert not h.replay_typed_split_segments(req, row, PIECES, [page], segments)


def test_optional_official_source_binding_is_typed_and_belongs_to_complete_requirement(local_pages):
    req, page, row = case(local_pages)
    binding = {k: page[k] for k in ('file', 'page', 'source_sha256')}
    req['sources'] = [binding]
    segments = h.build_typed_split_segments(req, row, PIECES, [page], source_binding=binding)
    assert segments and all(s['source_binding'] == binding for s in segments)
    validate_segments({**row, 'display_segments': segments}, required_sources=req['sources'])
    assert h.replay_typed_split_segments(req, row, PIECES, [page], segments, source_binding=binding)
    assert not h.replay_typed_split_segments(req, row, PIECES, [page], segments)
    for change in [{'page': True}, {'page': 1.0}, {'file': 'other.pdf'}, {'source_sha256': 'f' * 64}]:
        assert not h.build_typed_split_segments(req, row, PIECES, [page], source_binding={**binding, **change})

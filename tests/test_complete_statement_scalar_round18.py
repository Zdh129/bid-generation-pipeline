from copy import deepcopy
from pathlib import Path
import importlib.util
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT.parent
STAGE = ROOT / 'tools'
sys.path[:0] = [str(STAGE), str(ROOT / 'tests'), str(ROOT / 'tools')]
from test_feature_binding_independent_round11 import local_pages
from test_named_properties_independent_round13 import pages

spec = importlib.util.spec_from_file_location('R18_complete_statement_scalar', STAGE / 'complete_statement_scalar.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)

SOURCE = '配备滤波器磁环，具有紫外灭菌功能；温度.转速可编程段数30段。'
REQ = SOURCE.replace('30段', '≥30 段')


def raw(body=SOURCE, parent='', tail=''):
    return parent + '\n设备型号：MODEL-A\n5、' + body + '\n6、其他参数：明确\n' + tail


@pytest.mark.parametrize('source,req_text', [
    (SOURCE, REQ),
    (SOURCE.replace('30段', '40段'), REQ.replace('30 段', '40 段')),
    (SOURCE, REQ.replace('≥', '不低于')),
    ('具备数据导出功能；典型灵敏度偏移（标称加载下）：0.5mg。',
     '具备数据导出功能；典型灵敏度偏移（标称加载下）：≤0.5mg。'),
    ('具备数据导出功能；核心容量：150mL。', '具备数据导出功能；核心容量：≥150mL。'),
])
def test_complete_frame_preserves_every_source_word_actual_value_and_qualifier(local_pages, source, req_text):
    page = local_pages.page(raw(source))
    candidates = h.complete_statement_candidates(req_text, page)
    assert len(candidates) == 1
    c = candidates[0]; p = h.complete_statement_receipt(c)
    assert c['text'] == p['raw_quote'] == source
    assert p['semantic_graph']['source_relation'] == '='
    assert p['semantic_graph']['public_body_keeps_original_point_not_request_bound'] is True
    assert h.replay_complete_statement(req_text, [page], p, source)
    for part in p['parts']:
        assert page['text'][slice(*part['span'])] == part['raw_text']
    if '典型' in source:
        assert '典型' in c['text'] and p['semantic_graph']['bound_scope'] == 'same_declared_typical_metric'
        assert p['semantic_graph']['no_general_or_worst_case_guarantee'] is True


@pytest.mark.parametrize('source,req_text', [
    (SOURCE.replace('磁环，', '，'), REQ), (SOURCE.replace('具有紫外灭菌功能；', ''), REQ),
    (SOURCE.replace('温度.转速', '温度'), REQ), (SOURCE.replace('30段', '31段'), REQ),
    (SOURCE.replace('30段', '30.0段'), REQ), (SOURCE + '仅适用于标准样品。', REQ),
    (SOURCE, REQ.replace('≥', '>')), (SOURCE, REQ.replace('≥', '≤').replace('≥', '≤') + '（选配）'),
    ('具备导出功能；额定功率：81g。', '具备导出功能；额定功率：≥80g。'),
    ('具备导出功能；灵敏度偏移（标称加载下）：0.50mg。', '具备导出功能；灵敏度偏移（标称加载下）：≤0.5mg。'),
    ('具备导出功能；灵敏度偏移（标称加载下）：0.5MG。', '具备导出功能；灵敏度偏移（标称加载下）：≤0.5mg。'),
    ('具备导出功能；灵敏度偏移（标称加载下）：0.5mg。', '具备导出功能；灵敏度偏移（标称加载下）：≤0.5g。'),
    ('具备导出功能；灵敏度偏移（空载下）：0.5mg。', '具备导出功能；灵敏度偏移（标称加载下）：≤0.5mg。'),
    ('具备导出功能；典型重复性：0.5mg。', '具备导出功能；重复性：≤0.5mg。'),
    ('具备导出功能；重复性（5%载荷）：0.5mg。', '具备导出功能；重复性（10%载荷）：≤0.5mg。'),
    ('具备导出功能；测定精度：0.5mgB。', '具备导出功能；测定精度：≤0.5mgB。'),
    ('具备导出功能；容量：30L或40L。', '具备导出功能；容量：≥30L或40L。'),
    ('具备导出功能；通道数30段位。', '具备导出功能；通道数≥30段位。'),
])
def test_no_missing_AND_extra_condition_better_value_numeric_spelling_load_or_unit_substitution(local_pages, source, req_text):
    assert not h.complete_statement_candidates(req_text, local_pages.page(raw(source)))


@pytest.mark.parametrize('source,req_text', [
    ('具备导出功能；温度范围：4～60℃。', '具备导出功能；温度范围：4～≤60℃。'),
    ('具备导出功能；容量：10-30L。', '具备导出功能；容量：10-≥30L。'),
    ('具备导出功能；通道数10～30路。', '具备导出功能；通道数10～≥30路。'),
    ('具备导出功能；型号：30L。', '具备导出功能；型号：≥30L。'),
    ('具备导出功能；订货号：30L。', '具备导出功能；订货号：≥30L。'),
    ('具备导出功能；测量值：-0.5mg。', '具备导出功能；测量值：-≤0.5mg。'),
    ('额定功率：30W。', '额定功率：≤30W。'),
    ('附加功能：数显限温器，断电参数记忆内容积：230L。', '附加功能：数显限温器，断电参数记忆内容积：≥230L。'),
])
def test_range_endpoints_identifiers_and_single_scalar_fields_are_outside_this_checkpoint(local_pages, source, req_text):
    assert not h.complete_statement_candidates(req_text, local_pages.page(raw(source)))


@pytest.mark.parametrize('parent', ['以下均为选配：', '招标参数：', '要求值：', '仅供参考：',
                                    '典型数据：', '以下参数均为示例：', '本页参数均为样例：', '样品条件：粉末A'])
def test_parent_scope_cannot_be_reset_by_a_model_or_technical_heading(local_pages, parent):
    assert not h.complete_statement_candidates(REQ, local_pages.page(raw(parent=parent + '\n技术参数：')))


@pytest.mark.parametrize('footer', ['以上参数仅供参考。', '本页参数均为示例。', '以上全部为选配。'])
def test_new_shared_document_scope_predicate_blocks_closed_positive_statements(local_pages, footer):
    assert not h.complete_statement_candidates(REQ, local_pages.page(raw(tail=footer)))


def test_source_identity_model_role_approval_and_physical_closure_are_mandatory(local_pages):
    page = local_pages.page(raw())
    for altered in [dict(page, _local_source_page_receipt=str(page['_local_source_page_receipt'])),
                    dict(page, source_column='offered'), dict(page, offered_column=True),
                    dict(page, needs_review=True), dict(page, page=True), dict(page, device_seq=True),
                    dict(page, text=raw().replace('设备型号：MODEL-A\n', ''))]:
        assert not h.complete_statement_candidates(REQ, altered)
    assert not h.complete_statement_candidates(REQ, local_pages.page(raw().replace('设备型号：MODEL-A\n', '')))
    assert not h.complete_statement_candidates(REQ, local_pages.page(raw() + '\n型号：OTHER'))
    assert not h.complete_statement_candidates(REQ, local_pages.page(raw().replace('6、', '7、')))
    assert not h.complete_statement_candidates(REQ, local_pages.page(raw(), kind='brochure'))
    assert not h.complete_statement_candidates({'text': REQ, 'device_seq': 92}, page)


def test_next_numbered_independent_subject_predicate_closes_field_without_inventing_a_colon(local_pages):
    page = local_pages.page(raw().replace('其他参数：明确', '摇床内胆为圆弧角304不锈钢'))
    assert h.complete_statement_candidates(REQ, page)
    page = local_pages.page(raw().replace('其他参数：明确', '以上数据仅供参考'))
    assert not h.complete_statement_candidates(REQ, page)


@pytest.mark.parametrize('following', ['测试条件', '测量条件', '环境条件', '供货范围'])
def test_closing_condition_or_supply_scope_cannot_be_cut_out_as_an_unrelated_field(local_pages, following):
    page = local_pages.page(raw().replace('其他参数：明确', following + '：上述仅作功能演示'))
    assert not h.complete_statement_candidates(REQ, page)


def test_empty_explicit_peer_list_never_erases_the_current_page_documentwide_scope(local_pages):
    page = local_pages.page(raw(tail='以上参数仅供参考。'))
    assert not h.complete_statement_candidates(REQ, page, all_pages=[])


def test_cross_model_and_later_same_document_scope_do_not_create_authority(pages):
    corpus = pages([raw(), '设备型号：OTHER\n7、其他参数：明确'])
    assert not h.complete_statement_candidates(REQ, corpus[0], all_pages=corpus)
    corpus = pages([raw(), '7、其他参数：明确\n以上参数仅供参考。'])
    assert not h.complete_statement_candidates(REQ, corpus[0], all_pages=corpus)


def test_opaque_receipt_and_canonical_typed_proof_are_freshly_replayed(local_pages):
    page = local_pages.page(raw()); c = h.complete_statement_candidates(REQ, page)[0]
    p = h.complete_statement_receipt(c)
    assert h.complete_statement_receipt({**c, '_verified_complete_statement_scalar_receipt': str(c['_verified_complete_statement_scalar_receipt'])}) is None
    for field in ['semantic_graph', 'parts', 'source_model_context', 'parent_context', 'following_boundary']:
        altered = deepcopy(p); altered[field] = {'forged': True}
        assert not h.replay_complete_statement(REQ, [page], altered, c['text'])
    altered = deepcopy(p); altered['source_facts_and_all_qualifiers_preserved'] = 1
    assert not h.replay_complete_statement(REQ, [page], altered, c['text'])
    altered = deepcopy(p); altered['parent_context']['span'][0] = False
    assert not h.replay_complete_statement(REQ, [page], altered, c['text'])
    assert not h.replay_complete_statement(REQ, [page, page], p, c['text'])
    path = Path(page['source_path']); path.write_bytes(path.read_bytes() + b'\nsource mutation')
    assert h.complete_statement_receipt(c) is None and not h.replay_complete_statement(REQ, [page], p, c['text'])

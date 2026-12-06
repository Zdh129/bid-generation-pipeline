from copy import deepcopy
from pathlib import Path
import importlib.util
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]; BASE = ROOT.parent; STAGE = ROOT / 'tools'
sys.path[:0] = [str(STAGE), str(ROOT / 'tests'), str(ROOT / 'tools')]
from test_feature_binding_independent_round11 import local_pages
from test_named_properties_independent_round13 import pages
spec = importlib.util.spec_from_file_location('R19_supported_projection', STAGE / 'supported_property_projection.py')
h = importlib.util.module_from_spec(spec); spec.loader.exec_module(h)

OVER = '抗过载保护，可保护称重传感器，防止过载和秤盘意外掉落。'
SHELL = '全金属外壳，防止刺激性化学物质对传感器的影响，耐腐蚀'
CLEAN = '可以不借助工具轻松拆卸天平所有玻璃风罩，便于清洁天平；'
OR = '抗过载保护，可保护称重传感器，防止过载。'
SR = '耐腐蚀外壳，防止刺激性化学物质对传感器的影响。'
XR = '重现性：色度（x，y）+/-0.0004（去离子水）'


def source(parent=''):
    return parent + '\n投标型号：MODEL-A\n22.' + OVER + '\n23.' + SHELL + '\n24.' + CLEAN


def xy(value='0.0004', extra='0.4', water='去离子水', parent=''):
    return parent + '\n3、投标型号：MODEL-X\n4、技术参数：\n重现性\n色度(x,y)\n+/-' + value + '(' + water + '),△E ' + extra + '\n测量时间\n少于30秒\n光源\n5V,10W卤钨灯'


@pytest.mark.parametrize('req,raw', [(OR, source()), (SR, source()), (XR, xy())])
def test_closed_original_source_graph_is_display_only_and_replays_all_facts(local_pages, req, raw):
    page = local_pages.page(raw); c = h.property_projection_candidates(req, page)[0]; p = h.property_projection_receipt(c)
    assert p['semantic_approval'] is False and p['all_source_facts_preserved_in_complete_raw'] is True
    assert page['text'][slice(*p['source_span'])] == p['raw_quote']
    assert h.replay_property_projection(req, [page], p, c['text'])
    assert page['text'][slice(*p['following_boundary']['span'])] == p['following_boundary']['text']
    if req == OR:
        assert c['text'] == OR and p['source_extra']['independent_additional_effect'] == '防止秤盘意外掉落'
    elif req == SR:
        assert c['text'] == '全金属外壳，耐腐蚀，防止刺激性化学物质对传感器的影响。'
        assert p['property_graph']['material_does_not_imply_corrosion_resistance'] is True
    else:
        assert c['text'] == XR and '去离子水' in c['text']
        assert p['source_extra']['value_literal'] == '0.4' and p['property_graph']['value_literal'] == '0.0004'


@pytest.mark.parametrize('raw', [source().replace('可保护称重传感器，', ''), source().replace('防止过载和', '防止'),
    source().replace('抗过载保护', '不提供抗过载保护'), source().replace(OVER, OVER + '仅用于标准样品。'),
    source().replace(SHELL, '测试条件：上述仅作功能演示')])
def test_no_missing_requested_overload_action_negative_sample_or_unclosed_boundary(local_pages, raw):
    assert not h.property_projection_candidates(OR, local_pages.page(raw))


@pytest.mark.parametrize('raw', [source().replace('全金属外壳', '塑料外壳'), source().replace('，耐腐蚀', ''),
    source().replace('对传感器的影响', '对操作者的影响'), source().replace(CLEAN, '环境条件：上述仅作功能演示')])
def test_material_never_infers_corrosion_and_protected_object_cannot_change(local_pages, raw):
    assert not h.property_projection_candidates(SR, local_pages.page(raw))


@pytest.mark.parametrize('raw', [xy('0.4', '0.0004'), xy('0.0005'), xy(water='蒸馏水'),
    xy().replace('(去离子水)', ''), xy().replace('色度(x,y)', '△E'), xy().replace('重现性\n', '准确度\n'),
    xy().replace('测量时间\n少于30秒', '测试条件\n仅用于标准样品')])
def test_xy_metric_and_water_condition_are_not_borrowed_from_DeltaE_or_other_fields(local_pages, raw):
    assert not h.property_projection_candidates(XR, local_pages.page(raw))


@pytest.mark.parametrize('parent', ['以下均为选配：', '典型数据：', '以下参数均为示例：', '样品条件：粉末A', '招标参数：'])
def test_true_parent_scope_is_never_reset_by_technical_headings(local_pages, parent):
    assert not h.property_projection_candidates(OR, local_pages.page(source(parent + '\n技术参数：')))
    assert not h.property_projection_candidates(XR, local_pages.page(xy(parent=parent + '\n技术参数：')))


@pytest.mark.parametrize('footer', ['以上参数仅供参考。', '本页参数均为示例。', '以上全部为选配。'])
def test_shared_global_scope_is_checked_even_with_empty_peer_list(local_pages, footer):
    page = local_pages.page(source() + '\n' + footer)
    assert not h.property_projection_candidates(OR, page, all_pages=[])


def test_cross_model_later_negative_and_typed_local_authority_are_not_silently_ignored(pages, local_pages):
    corpus = pages([source(), '25.本机不提供抗过载保护\n26.其他参数：明确'])
    assert not h.property_projection_candidates(OR, corpus[0], all_pages=corpus)
    corpus = pages([source(), '投标型号：OTHER\n25.其他参数：明确'])
    assert not h.property_projection_candidates(OR, corpus[0], all_pages=corpus)
    page = local_pages.page(source())
    for changed in [dict(page, source_column='required'), dict(page, offered_column=True), dict(page, page=True),
                    dict(page, _local_source_page_receipt=str(page['_local_source_page_receipt']))]:
        assert not h.property_projection_candidates(OR, changed)
    c = h.property_projection_candidates(OR, page)[0]; p = h.property_projection_receipt(c)
    assert h.property_projection_receipt(dict(c, _verified_supported_property_projection_receipt=str(c['_verified_supported_property_projection_receipt']))) is None
    q = deepcopy(p); q['semantic_approval'] = 0
    assert not h.replay_property_projection(OR, [page], q, c['text'])
    q = deepcopy(p); q['parent_context']['span'][0] = False
    assert not h.replay_property_projection(OR, [page], q, c['text'])
    path = Path(page['source_path']); path.write_bytes(path.read_bytes() + b'\nchanged original')
    assert h.property_projection_receipt(c) is None


def test_display_adapter_does_not_upgrade_pending_negative_or_uncited_source(local_pages):
    page = local_pages.page(source()); candidate = h.property_projection_candidates(OR, page)[0]; p = h.property_projection_receipt(candidate)
    evidence = {k: page[k] for k in h._IDENTITY if k != 'device_seq'}
    old = dict(req_text=OR, verdict='无偏离', offered_text=p['raw_quote'], evidence=[dict(evidence, snippet=p['raw_quote'])])
    new = h.project_supported_result(OR, [page], old)
    assert new['verdict'] == old['verdict'] and new['offered_text'] == OR
    for change in [dict(verdict='无证据待确认'), dict(verdict='负偏离'), dict(source_conflict=True),
                   dict(needs_project_confirmation=True), dict(needs_review=True), dict(evidence=[]),
                   dict(req_text='另一个要求')]:
        before = {**old, **change}; assert h.project_supported_result(OR, [page], before) is before
    before = {**old, 'evidence': [dict(evidence, page=True, snippet=p['raw_quote'])]}
    assert h.project_supported_result(OR, [page], before) is before

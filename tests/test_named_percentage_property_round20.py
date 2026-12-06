from pathlib import Path
import importlib.util
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'tools'),str(ROOT/'.deps')]
from test_feature_binding_independent_round11 import local_pages
import complete_statement_scalar as h

SOURCE = '摇床内胆为圆弧角（R角）304抑菌不锈钢，抑菌效果99.9%，拥有抑菌检测；底部可全方位防水冲洗。'
REQ = SOURCE.replace('效果99.9%', '效果≥99.9%')


def raw(body=SOURCE, next_field='其他参数：明确'):
    return '设备型号：MODEL-A\n6、' + body + '\n7、' + next_field


@pytest.mark.parametrize('value', ['0', '99.9', '100'])
def test_percentage_is_named_same_literal_metric_with_full_AND_and_material_grade_retained(local_pages, value):
    source = SOURCE.replace('99.9', value); req = REQ.replace('99.9', value)
    p = local_pages.page(raw(source)); c = h.complete_statement_candidates(req, p)[0]; proof = h.complete_statement_receipt(c)
    assert c['text'] == source
    assert proof['semantic_graph']['scalar_binding']['role'] == 'explicit_named_percentage_property'
    assert proof['semantic_graph']['source_value_literal'] == proof['semantic_graph']['target_value_literal'] == value
    assert proof['semantic_graph']['all_original_numeric_literals'] == ['304', value]
    assert h.replay_complete_statement(req, [p], proof, source)


@pytest.mark.parametrize('source,req', [(SOURCE.replace('99.9', '100.1'), REQ.replace('99.9', '100.1')),
    (SOURCE.replace('99.9', '99.90'), REQ), (SOURCE.replace('抑菌效果99.9%', '抑菌效果可达99.9%'), REQ),
    (SOURCE.replace('99.9%', '0.999'), REQ), (SOURCE.replace('抑菌效果', '抑菌类型'), REQ),
    (SOURCE.replace('拥有抑菌检测；', ''), REQ), (SOURCE.replace('304', '316'), REQ)])
def test_no_invalid_percent_domain_capability_maximum_fraction_conversion_or_missing_AND(local_pages, source, req):
    assert not h.complete_statement_candidates(req, local_pages.page(raw(source)))


def test_actual_style_leading_affirmative_next_item_remains_outside_old_closing_grammar(local_pages):
    # The percentage role does NOT silently extend declaration closure. The
    # real P11 item7 begins this way; a separate scope review is still needed.
    p = local_pages.page(raw(next_field='配备中空钢化玻璃窗，玻璃窗和门可加热。'))
    assert h._frame(SOURCE, REQ)['scalar_binding']['role'] == 'explicit_named_percentage_property'
    assert not h.complete_statement_candidates(REQ, p)


def test_complete_real_original_next_item_and_its_own_boundary_can_close_percentage_only(local_pages):
    closing = '配备中空钢化玻璃窗，玻璃窗和门可加热。'
    p = local_pages.page(raw(next_field=closing) + '\n8、显示方式：LCD触摸屏')
    c = h.complete_statement_candidates(REQ, p)[0]; proof = h.complete_statement_receipt(c)
    boundary = proof['following_boundary']; grammar = boundary['independent_closing_grammar']['grammar']
    assert grammar['complete_original_text'] == closing
    assert '除雾' not in grammar['complete_original_text'] and '观察效果' not in grammar['complete_original_text']
    assert proof['semantic_graph']['scalar_binding']['role'] == 'explicit_named_percentage_property'
    assert h.replay_complete_statement(REQ, [p], proof, SOURCE)


def test_a_wrapped_condition_after_the_first_next_line_is_not_hidden(local_pages):
    next_item = '配备中空钢化玻璃窗，玻璃窗和门可加热。\n仅在规定测试条件下才可满足以上功能'
    p = local_pages.page(raw(next_field=next_item) + '\n8、显示方式：LCD触摸屏')
    assert not h.complete_statement_candidates(REQ, p)


def test_leading_verb_closure_does_not_expand_the_old_count_or_other_scalar_protocol(local_pages):
    body = '配备滤波器磁环，具有紫外灭菌功能；温度.转速可编程段数30段。'
    req = body.replace('30段', '≥30段')
    p = local_pages.page(raw(body, next_field='配备中空钢化玻璃窗，玻璃窗和门可加热。') + '\n8、显示方式：LCD触摸屏')
    assert not h.complete_statement_candidates(req, p)

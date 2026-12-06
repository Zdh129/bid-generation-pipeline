"""Independent closed physical field projection, without semantic authority."""
from copy import deepcopy
from pathlib import Path
import pytest

from test_feature_binding_independent_round11 import local_pages
from source_field_projection import build_field_projection, field_projection_receipt, replay_field_projection


HEADER = '型号\t容积\t外形尺寸/内胆尺寸W*D*H（mm）\t控温范围℃\t控湿范围%RH\t备注'
ROW = 'HSD-150\t0.15m³\t580*540*1290/480*480*710\t-10~70℃\t40%-95%\t温度精度：0.1℃；波动度≤1℃；均匀度：±1.5℃'
CASES = [
    ('控温范围：-10℃—70℃', HEADER + '\n' + ROW, '控温范围：-10~70℃', 'brochure'),
    ('核心容量:不小于150L', '设备型号：M-150\n★核心容量:150L\n★控温范围:有光照10～50℃无光照0～50℃', '核心容量:150L', 'confirm'),
    ('使用温度范围：培养：RT+5-80℃；干燥：80-300℃',
     '技术参数：\n型号：GP-230BE\n性能：使用温度范围：培养：RT+5-80℃干燥：80-300℃\n温度分辨率：0.1℃',
     '使用温度范围：培养：RT+5-80℃干燥：80-300℃', 'other'),
]


@pytest.mark.parametrize('requirement,raw,body,kind', CASES)
def test_projection_keeps_complete_actual_value_with_exact_physical_scope(local_pages, requirement, raw, body, kind):
    page = local_pages.page(raw, kind=kind)
    candidate = build_field_projection(requirement, page)
    assert candidate and candidate['text'] == body
    proof = field_projection_receipt(candidate)
    assert proof['semantic_approval'] is False
    assert proof['claimed_body'] == body
    assert raw[slice(*proof['source_span'])] == proof['raw_quote']
    for part in proof['parts']:
        assert raw[slice(*part['span'])] == part['raw_text']
    for key in ['parent_context', 'following_boundary']:
        assert raw[slice(*proof[key]['span'])] == proof[key]['text']
    assert replay_field_projection(requirement, [page], proof, body)
    if requirement.startswith('控温'):
        assert proof['source_table_model'] == 'HSD-150'
        assert proof['table_model_context_not_project_identity'] is True
    else:
        assert proof['source_model_context_not_project_identity'] is True


@pytest.mark.parametrize('requirement,raw,body,kind', CASES)
def test_projection_needs_typed_local_identity_and_current_source_bytes(local_pages, requirement, raw, body, kind):
    bare = local_pages.page(raw, trusted=False, kind=kind, approved=True)
    assert build_field_projection(requirement, bare) is None
    page = local_pages.page(raw, kind=kind)
    candidate = build_field_projection(requirement, page); proof = field_projection_receipt(candidate)
    for change in [{'source_column': False}, {'_verified_offered_column_receipt': {}},
        {'device_seq': 92}, {'page': True}, {'kind': 'another-kind'}, {'text': raw + '\n仅供参考'},
        {'_local_source_page_receipt': str(page['_local_source_page_receipt'])}]:
        changed = dict(page, **change)
        assert build_field_projection(requirement, changed) is None
        assert not replay_field_projection(requirement, [changed], proof, body)
    assert field_projection_receipt(dict(candidate, text=body + '，含选配')) is None
    changed = dict(candidate, _verified_source_field_projection_receipt=str(candidate['_verified_source_field_projection_receipt']))
    assert field_projection_receipt(changed) is None
    for key in ['source_span', 'parts', 'claimed_body', 'parent_context', 'following_boundary', 'semantic_approval']:
        altered = deepcopy(proof)
        if key == 'source_span': altered[key][0] += 1
        elif key == 'parts': altered[key][0]['raw_text'] = '伪造标签'
        elif key == 'claimed_body': altered[key] = requirement
        elif key == 'parent_context': altered[key]['text'] = '可选配置：'
        elif key == 'following_boundary': altered[key]['text'] = '仅供参考'
        else: altered[key] = True
        assert not replay_field_projection(requirement, [page], altered, body), key
    path = Path(page['source_path']); path.write_bytes(path.read_bytes() + b'\nchanged source')
    assert build_field_projection(requirement, page) is None


def test_table_does_not_borrow_numeric_values_or_claim_a_project_model(local_pages):
    raw = HEADER + '\n' + ROW.replace('-10~70℃', '40~95℃').replace('40%-95%', '10%-70%')
    candidate = build_field_projection('控温范围：-10℃—70℃', local_pages.page(raw, kind='brochure'))
    assert candidate['text'] == '控温范围：40~95℃'
    assert field_projection_receipt(candidate)['source_table_model'] == 'HSD-150'
    for malformed in [HEADER + '\n' + ROW + '\n' + ROW.replace('150', '250'),
                      HEADER.replace('控温范围℃', '控湿范围%RH') + '\n' + ROW,
                      HEADER + '\n' + ROW + '\n仅供参考']:
        assert build_field_projection('控温范围：-10℃—70℃', local_pages.page(malformed, kind='brochure')) is None


def test_capacity_never_replaces_actual_value_with_required_threshold_or_next_field(local_pages):
    req = '核心容量:不小于150L'
    raw = '设备型号：M-150\n★核心容量:140L\n★控温范围:150℃'
    candidate = build_field_projection(req, local_pages.page(raw))
    assert candidate['text'] == '核心容量:140L'
    assert field_projection_receipt(candidate)['semantic_approval'] is False
    for changed in [raw.replace('140L', '150L，仅限展示样机'), raw.replace('140L', '150℃'),
                    raw.replace('设备型号：M-150\n', ''), raw.replace('★控温范围:150℃', '仅在特定条件下')]:
        assert build_field_projection(req, local_pages.page(changed)) is None


def test_temperature_modes_and_same_field_conditions_cannot_be_truncated(local_pages):
    req, raw, body, kind = CASES[2]
    for changed in [raw.replace('干燥：80-300℃', ''), raw.replace('培养：RT+5-80℃', ''),
                    raw.replace('培养：RT+5-80℃干燥：80-300℃', '干燥：RT+5-80℃培养：80-300℃'),
                    raw.replace('RT+5', '5'), raw.replace('80-300℃\n', '80-300℃（仅限特定样品）\n'),
                    raw.replace('温度分辨率：0.1℃', '仅在20℃条件下')]:
        assert build_field_projection(req, local_pages.page(changed, kind=kind)) is None


@pytest.mark.parametrize('scope', ['本页仅供参考：', '可选配置：', '以下均不提供：', '其他型号：'])
def test_parent_exclusions_survive_child_technical_header(local_pages, scope):
    for req, raw, body, kind in CASES:
        assert build_field_projection(req, local_pages.page(scope + '\n技术参数：\n' + raw, kind=kind)) is None


@pytest.mark.parametrize('scope', ['本节不具备：', '以下不支持：', '以下没有：', '招标参数：', '要求值：'])
def test_generic_denial_and_required_role_cannot_issue_a_display_projection(local_pages, scope):
    for req, raw, body, kind in CASES:
        assert build_field_projection(req, local_pages.page(scope + '\n技术参数：\n' + raw, kind=kind)) is None


@pytest.mark.parametrize('source_fact', ['不锈钢外壳', '不低于安全标准', '无油压缩机：',
    '不均匀度：≤±1.5℃', '不均匀度：≤±5%RH'])
def test_ordinary_positive_words_and_complete_independent_metric_do_not_imply_absence(local_pages, source_fact):
    for req, raw, body, kind in CASES:
        candidate = build_field_projection(req, local_pages.page(source_fact + '\n' + raw, kind=kind))
        assert candidate and candidate['text'] == body


def test_an_independent_metric_label_does_not_hide_a_following_negative_clause(local_pages):
    for req, raw, body, kind in CASES:
        for false_metric in ['不均匀度：≤±1.5℃，不具备下列功能',
                             '不均匀度：≤±5%RH\n以下不支持：']:
            assert build_field_projection(req, local_pages.page(false_metric + '\n' + raw, kind=kind)) is None


def test_other_three_source_candidates_are_not_silently_added_to_the_minimum_checkpoint(local_pages):
    for req, raw in [
        ('控湿范围：40～95%RH', HEADER + '\n' + ROW),
        ('材质：镜面不锈钢工作室，外壳：冷轧钢板', '型号：GP-230BE\n工作室\n镜面不锈钢工作室\n外壳\n冷轧钢板'),
        ('重现性：色度(x,y)+/-0.0004(去离子水)', '型号：PFXi-195/1\n重现性\n色度(x,y)\n+/-0.0004(去离子水),△E 0.4')]:
        assert build_field_projection(req, local_pages.page(raw)) is None

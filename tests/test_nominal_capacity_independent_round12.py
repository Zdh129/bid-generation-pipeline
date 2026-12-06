"""Independent final-judge scope and frozen-source checks for nominal volume."""
import pytest

from test_feature_binding_independent_round11 import local_pages, rewrite_case
from test_sourceclaim_freeze_independent_round10 import freeze_case, freeze
from nominal_capacity import compare_nominal_capacity


@pytest.mark.parametrize('requirement,source', [
    ('容积：230-300L', '容积：230L'),
    ('内腔容积：230-300L', '内腔容积：300L'),
    ('内容积：230000-300000mL', '内容积：0.23m³'),
])
def test_nominal_selection_band_accepts_boundary_point_without_rewriting_source(local_pages, requirement, source):
    result = local_pages.decide(requirement, source)
    assert result['verdict'] == '无偏离'
    assert result['offered_text'] == source
    assert result['offered_source_text'] == source
    assert result['offered_text'] != requirement


@pytest.mark.parametrize('source', ['容积：229.99L', '容积：300.01L'])
def test_nominal_selection_outside_band_is_not_approved(local_pages, source):
    assert local_pages.decide('容积：230-300L', source)['verdict'] == '负偏离'


@pytest.mark.parametrize('scope', ['可选配置：', '以下均不提供：', '本页仅供参考：', '其他型号：'])
def test_nominal_point_cannot_escape_its_parent_exclusion(local_pages, scope):
    result = local_pages.decide('内腔容积：230-300L', scope + '\n内腔容积：230L')
    assert result['verdict'] not in {'无偏离', '正偏离'}


@pytest.mark.parametrize('source', ['容积：230L（选配）', '容积：230L（典型值）',
    '容积：230L，仅在特定条件下', '容积：≥230L', '容积：可调230L', '容积：230ML'])
def test_only_complete_unqualified_exact_nominal_volume_enters_the_new_comparison(source):
    assert compare_nominal_capacity('容积：230-300L', source)[0] is None


@pytest.mark.parametrize('requirement,source', [
    ('温度范围：230-300℃', '温度范围：230℃'),
    ('测量范围：230-300L', '测量范围：230L'),
    ('容积：230-300L', '温度：230℃'),
    ('容积：230-300L', '容量读数：230mL'),
])
def test_operating_ranges_and_other_objects_do_not_become_nominal_selection(local_pages, requirement, source):
    assert compare_nominal_capacity(requirement, source)[0] is None
    assert local_pages.decide(requirement, source)['verdict'] not in {'无偏离', '正偏离'}


def test_real_freeze_keeps_exact_nominal_source_value_and_original_evidence(freeze_case):
    rewrite_case(freeze_case, '内容积：230-300L', '技术参数：\n内容积：230L')
    effective = freeze(freeze_case)['clauses'][0]['effective']
    assert effective['verdict'] == '无偏离'
    assert effective['offered_text'] == effective['offered_source_text'] == '内容积：230L'
    assert any(item['snippet'] == '内容积：230L' for item in effective['evidence'])

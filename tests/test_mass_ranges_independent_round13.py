"""Independent mass-range endpoint coverage and immutable actual-unit body."""
import pytest

from test_feature_binding_independent_round11 import local_pages,rewrite_case
from test_sourceclaim_freeze_independent_round10 import freeze_case,freeze
from mass_measurement_ranges import compare_mass_measurement_range


@pytest.mark.parametrize('req,source',[
    ('称量范围：0.1g-200g','称量范围：0.1mg-200g'),
    ('量程至少覆盖：100mg-200g','量程：0.1g-0.2kg'),
    ('测量范围：0.001kg-0.2kg','测量范围：100mg-250g'),
])
def test_separately_typed_mass_endpoints_cover_request_and_keep_actual_source(local_pages,req,source):
    result=local_pages.decide(req,source)
    assert result['verdict']in {'无偏离','正偏离'}
    assert result['offered_text']==source and result['offered_source_text']==source


@pytest.mark.parametrize('source',['称量范围：0.2g-200g','称量范围：0.1mg-199g'])
def test_missing_either_requested_mass_endpoint_is_a_true_negative(local_pages,source):
    assert local_pages.decide('称量范围：0.1g-200g',source)['verdict']=='负偏离'


@pytest.mark.parametrize('source',['称量范围：0.1MG-200g','单模块传感器（量程200g，0.1mg）',
    '温度范围：0.1℃-200℃','称量范围：0.1mg-200g（典型值）',
    '称量范围：0.1mg-200g（选配）','称量范围：0.1mg-200g，仅限指定样品'])
def test_invalid_units_disjoint_sensor_values_or_source_limits_do_not_enter_mass_comparison(local_pages,source):
    assert compare_mass_measurement_range('称量范围：0.1g-200g',source)[0]is None
    assert local_pages.decide('称量范围：0.1g-200g',source)['verdict']not in {'无偏离','正偏离'}


@pytest.mark.parametrize('parent',['可选配置：','以下仅为典型数据：','本页仅供参考：','以下均不提供：','招标参数：','要求值：'])
def test_mass_range_cannot_be_borrowed_from_parent_limit_or_required_role(local_pages,parent):
    result=local_pages.decide('称量范围：0.1g-200g',parent+'\n称量范围：0.1mg-200g')
    assert result['verdict']not in {'无偏离','正偏离'}


def test_required_column_flag_cannot_become_a_mass_measurement_offer(local_pages):
    assert local_pages.decide('称量范围：0.1g-200g','称量范围：0.1mg-200g',
        source_column='required')['verdict']not in {'无偏离','正偏离'}


def test_real_freeze_preserves_more_capable_actual_lower_endpoint_and_original_units(freeze_case):
    req='称量范围：0.1g-200g';source='称量范围：0.1mg-200g'
    rewrite_case(freeze_case,req,source,expected_verdict='正偏离')
    effective=freeze(freeze_case)['clauses'][0]['effective']
    assert effective['verdict']=='无偏离'
    assert effective['offered_text']==effective['offered_source_text']==source
    assert effective['offered_text']!=req

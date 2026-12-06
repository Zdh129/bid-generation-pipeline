"""Independent explicit comma-conjunction requirements retain extra functions."""
import json
import pytest

from test_feature_binding_independent_round11 import local_pages


@pytest.mark.parametrize('join', ['且具有','并且具有','并具有','同时具有'])
def test_missing_independent_function_cannot_borrow_the_satisfied_numeric_constraint(local_pages, join):
    req='核心容量:不小于150L，'+join+'远程报警功能'
    result=local_pages.decide(req,'核心容量:150L')
    assert result['verdict']=='无证据待确认'


@pytest.mark.parametrize('join', ['且具有','并且具有','并具有','同时具有'])
def test_complete_same_sentence_proves_both_numeric_and_function_parts(local_pages, join):
    req='核心容量:不小于150L，'+join+'远程报警功能'
    source='核心容量:150L，'+join+'远程报警功能'
    result=local_pages.decide(req,source)
    assert result['verdict'] in {'无偏离','正偏离'}
    assert '150L'in result['offered_source_text'] and '远程报警功能'in result['offered_source_text']


@pytest.mark.parametrize('source', ['核心容量:150L，且不具备远程报警功能',
    '核心容量:150L，且可选配远程报警功能','核心容量:150L，且远程报警功能需另购'])
def test_negative_or_optional_function_cannot_hide_behind_a_matching_capacity(local_pages, source):
    result=local_pages.decide('核心容量:不小于150L，且具有远程报警功能',source)
    assert result['verdict'] not in {'无偏离','正偏离'}
    assert source in json.dumps(result,ensure_ascii=False)


def test_normal_comma_separated_voltage_frequency_and_power_constraints_still_compare(local_pages):
    req='电源：220V，50Hz，功率：不低于100W'
    source='电源：220V，50Hz，功率：120W'
    result=local_pages.decide(req,source)
    assert result['verdict']in {'无偏离','正偏离'}
    assert all(value in result['offered_source_text']for value in ['220V','50Hz','120W'])

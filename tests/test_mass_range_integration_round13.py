"""A closed mass range cannot borrow independent sensor values on its page."""
from test_feature_binding_independent_round11 import local_pages


def test_complete_range_is_compared_separately_from_sensor_scalar_metadata(local_pages):
    source = ('1、称量范围：0.1mg-200g\n'
              '2、采用单模块传感器（量程200g，0.1mg）确保称量结果准确')
    result = local_pages.decide('量程至少覆盖：0.1g-200g', source)
    assert result['verdict'] in {'无偏离', '正偏离'}
    assert result['offered_text'] == result['offered_source_text'] == '称量范围：0.1mg-200g'
    assert any('量程200g，0.1mg' in item['snippet'] for item in result['evidence'])


def test_sensor_scalar_metadata_does_not_repair_an_incomplete_range(local_pages):
    source = ('1、称量范围：0.2g-200g\n'
              '2、采用单模块传感器（量程200g，0.1mg）确保称量结果准确')
    result = local_pages.decide('量程至少覆盖：0.1g-200g', source)
    assert result['verdict'] == '负偏离'
    assert result['offered_text'] == '称量范围：0.2g-200g'


def test_conflicting_complete_range_and_denial_are_still_retained(local_pages):
    conflict = local_pages.decide('量程至少覆盖：0.1g-200g',
        '1、称量范围：0.1mg-200g\n2、称量范围：0.2g-200g')
    assert conflict['verdict'] == '负偏离' and conflict['source_conflict'] is True
    denial = local_pages.decide('量程至少覆盖：0.1g-200g',
        '1、称量范围：0.1mg-200g\n2、量程未提供')
    assert denial['verdict'] not in {'无偏离', '正偏离'}

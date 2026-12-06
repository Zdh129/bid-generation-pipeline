"""Independent type/scope checks over native ambient and scanned length facts."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import os
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'tests')]
import test_new_source_fact_roles as fixture


def test_ambient_coverage_uses_source_endpoints_and_keeps_every_environment_condition(tmp_path):
    c = fixture.ambient_bundle(tmp_path)
    req, pages, row, freeze = fixture.modelcase(c, '工作环境温度：8～30℃')
    assert row['verdict'] == '无偏离'
    assert row['offered_text'] == '工作环境：温度7－31℃，湿度80%RH以下，无腐蚀性气体'
    actual = freeze()['clauses'][0]['effective']
    assert actual['offered_text'] == row['offered_text']
    proof = actual['verified_source_claim']
    assert proof['source_graph']['kind'] == 'working_environment_temperature_range'
    assert [x['raw_text'] for x in proof['source_graph']['source_environment_conditions']] == ['湿度80%RH以下', '无腐蚀性气体']
    assert proof['comparison']['within_requested_bounds'] is True
    assert actual['machine_positive_authorization']['protocol'] == 'local_machine_positive_authorization_v1'


def test_ambient_uncovered_lower_endpoint_is_a_real_negative_and_cannot_be_overwritten(tmp_path):
    c = fixture.ambient_bundle(tmp_path)
    req, pages, row, freeze = fixture.modelcase(c, '工作环境温度：6～31℃')
    assert row['verdict'] == '负偏离'
    assert '温度7－31℃，湿度80%RH以下，无腐蚀性气体' in row['offered_text']
    assert freeze()['clauses'][0]['effective']['verdict'] == '负偏离'
    fake = deepcopy(row); fake['verdict'] = '无偏离'
    with pytest.raises(ValueError):
        freeze(fake)


@pytest.mark.parametrize('text', ['控温范围：7～31℃', '工作环境温度：7～31℃，且具有报警功能',
    '工作环境温度：7～31K', '工作环境温度：7～31℃（湿度不限）'])
def test_ambient_source_cannot_cover_a_control_property_added_function_or_relaxed_condition(tmp_path, text):
    c = fixture.ambient_bundle(tmp_path)
    assert not fixture.candidates(text, fixture.attached(c))


def test_phi_frame_keeps_original_printed_marker_value_unit_and_standard_qualification(tmp_path):
    c = fixture.phi_bundle(tmp_path)
    req, pages, row, freeze = fixture.modelcase(c, '板振幅：Ф12mm（标配）。')
    assert row['verdict'] == '无偏离'
    actual = freeze()['clauses'][0]['effective']
    assert actual['offered_text'] == actual['offered_source_text'] == '板振幅：Φ12mm（标配）。'
    graph = actual['verified_source_claim']['source_graph']
    assert graph['value'] == '12' and graph['unit'] == 'mm'
    assert graph['qualifiers'] == '(标配)'
    assert graph['source_text_authority'] == 'reviewed_scanned_PDF_transcription_not_native_Unicode'
    assert graph['radius_or_diameter_conversion_performed'] is False


@pytest.mark.parametrize('kind', ['ambient', 'phi'])
@pytest.mark.parametrize('changed', ['body_condition', 'condition_graph', 'native_authority', 'request_role'])
def test_full_mounted_provider_proof_cannot_remove_conditions_or_change_source_authority(tmp_path, kind, changed):
    c = fixture.ambient_bundle(tmp_path) if kind == 'ambient' else fixture.phi_bundle(tmp_path)
    req, pages, row, freeze = fixture.modelcase(c, '工作环境温度：7～31℃' if kind == 'ambient' else '板振幅：Ф12mm（标配）')
    row = deepcopy(row); proof = deepcopy(row['verified_source_claim'])
    if changed == 'body_condition':
        row['offered_text'] = row['offered_text'].replace('，湿度80%RH以下，无腐蚀性气体', '').replace('（标配）', '')
        proof['claimed_body'] = row['offered_text']
    elif changed == 'condition_graph':
        proof['source_graph']['source_environment_conditions' if kind == 'ambient' else 'qualifiers'] = []
    elif changed == 'native_authority':
        proof['source_graph']['source_text_authority'] = 'native_unicode_approved_by_API'
    elif changed == 'request_role':
        proof['request_graph']['kind'] = 'humidity_control_range'
    row['verified_source_claim'] = deepcopy(proof)
    for item in row['evidence'] + row['offered_components']:
        if item.get('verified_source_claim'):
            item['verified_source_claim'] = deepcopy(proof)
    row['machine_positive_authorization'] = {'mode': 'validated_local_source_result', 'approved': True}
    with pytest.raises(ValueError):
        freeze(row)


@pytest.mark.parametrize('kind, other', [
    ('ambient', '型号：AM-17\n工作环境温度：7－31℃，仅用于指定样品'),
    ('ambient', '型号：AM-17\n工作环境温度：8－31℃'),
    ('phi', '型号：MX-B2\n板振幅：Φ12mm（标配），仅用于演示'),
    ('phi', '型号：MX-B2\n板振幅：Φ12mm（另购）'),
])
def test_same_model_other_original_cannot_withdraw_a_condition_by_deleting_all_proofs(tmp_path, kind, other):
    c = fixture.ambient_bundle(tmp_path) if kind == 'ambient' else fixture.phi_bundle(tmp_path)
    req, pages, row, freeze = fixture.modelcase(c, '工作环境温度：7～31℃' if kind == 'ambient' else '板振幅：Ф12mm（标配）', other)
    assert row['verdict'] not in {'无偏离', '正偏离', '响应'}
    fake = deepcopy(row); fake.update(verdict='无偏离', source_conflict=False, needs_project_confirmation=False)
    fake.pop('verified_source_claim', None)
    for item in fake['evidence'] + fake['offered_components']:
        item.pop('verified_source_claim', None)
    with pytest.raises(ValueError):
        freeze(fake)

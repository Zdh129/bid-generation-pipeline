from pathlib import Path
import sys,pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'.deps')]
from source_fact_request_types import parse_requirement as req,parse_sd_source_declaration as src,compare_typed_values as compare

@pytest.mark.parametrize('text',['温度范围至少覆盖：40-230℃','干燥温度范围：-10℃～60℃','控湿范围：40～95%RH'])
def test_anchored_range_roles_do_not_consume_an_independent_increment(text):assert req(text)

@pytest.mark.parametrize('text',['温度分辨率：1℃','温度调节增量：1℃','环境温度范围：5-35℃','温度范围：RT+10-300℃',
 '控湿范围：40-95%rh','温度范围：40-230℃，且具有远程报警功能','温度范围：230-40℃','重复性(sd)(2MG)：≤0.05%'])
def test_unproved_objects_units_modes_and_extra_AND_are_not_partially_approved(text):assert req(text)is None


def test_two_and_ten_gram_metrics_do_not_lend_their_better_values():
 r=req('重复性（sd）(2g)：≤0.05%')
 assert compare(r,src('重复性（sd）2g样品：0.05%；'))['within_requested_bounds']is True
 assert compare(r,src('重复性（sd）10g样品：0.01%；'))is None
 assert compare(r,src('重复性（sd）2g样品：0.06%；'))['within_requested_bounds']is False


def test_explicit_water_material_cannot_be_removed_or_invented():
 general=req('重复性（sd）(2g)：≤0.05%');water=req('重复性（sd）(2g水样)：≤0.05%')
 assert compare(general,src('重复性（sd）2g水样：0.05%；'))is None
 assert compare(water,src('重复性（sd）2g样品：0.05%；'))is None
 p=compare(water,src('重复性（sd）2g水样：0.05%；'));assert p['within_requested_bounds']is True and p['authority_issued']is False

@pytest.mark.parametrize('text',['重复性(sd)2g样品：0.05%（典型）','重复性(sd)2g样品：0.05%（选配）',
 '准确度(sd)2g样品：0.05%','重复性(sd)2g样品：0.05MG','重复性(sd)2g样品：0.05%，需另购'])
def test_sd_qualifiers_roles_and_units_are_never_stripped(text):assert src(text)is None


def test_typed_value_objects_still_reject_boolean_numeric_literals_and_wrong_physical_unit_domains():
 r=req('重复性(sd)(2g)：≤0.05%');s=src('重复性(sd)2g样品：0.05%');s['value_literal']=True;assert compare(r,s)is None
 r=req('温度范围至少覆盖：40-230℃');assert compare(r,{'kind':'drying_temperature_range','lower_literal':'40','upper_literal':'230','unit_dimension':'mass_g'})is None

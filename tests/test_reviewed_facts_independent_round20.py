"""Independent local fact authority and typed mathematical-scope guards."""
from pathlib import Path
from copy import deepcopy
import json,sys
import pytest
R=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(R/'tests'),str(R/'tools'),str(R/'.deps')]
from test_reviewed_source_fact_loader import localcase,sha,save
import reviewed_source_facts as f
from source_fact_request_types import parse_requirement,parse_sd_source_declaration,compare_typed_values

def issue(c):
 spec=c['config']();pages=f.attach_reviewed_source_facts(c['root'],{91:[c['page']]},spec)[91]
 return spec,pages

def test_fact_authority_is_source_only_and_independent_increment_retained(localcase):
 c=localcase;spec,pages=issue(c);rs=f.reviewed_fact_receipts(pages[0],all_pages=pages);assert len(rs)==1
 p=rs[0].metadata();assert p['source_fact_only_no_bid_semantic_approval']is True
 assert p['parsed_source']['kind']=='drying_temperature_range'and p['parsed_source']['independent_increment_literal']=='1'
 assert not any(k in p for k in ['verdict','offered_text','claimed_body','score'])

def test_provider_approval_plain_data_and_serialized_capability_are_inert(localcase):
 c=localcase;spec,pages=issue(c);key=f._KEY
 with pytest.raises(TypeError):f.LocalReviewedSourceFactReceipt('{"approved":true}')
 clean=f.attach_reviewed_source_facts(c['root'],{91:[dict(pages[0],approved=True,**{key:[str(pages[0][key][0])]})]})[91]
 assert key not in clean[0] and not f.reviewed_fact_receipts(clean[0],all_pages=clean)
 assert not f.reviewed_fact_receipts(dict(pages[0],**{key:[str(pages[0][key][0])]}),all_pages=pages)

@pytest.mark.parametrize('which',['review_file','fact_file','actual_original_file'])
def test_previously_issued_receipt_is_stale_after_bytes_change(localcase,which):
 c=localcase;spec,pages=issue(c)
 target=c[{'review_file':'review_path','fact_file':'facts_path','actual_original_file':'source'}[which]]
 target.write_bytes(target.read_bytes()+b' ')
 assert not f.reviewed_fact_receipts(pages[0],all_pages=pages)

@pytest.mark.parametrize('bad',['field_bool','parent_negative','following_reversed','following_after_EOF','missing_model','wrong_field_value'])
def test_hash_bound_review_does_not_replace_original_span_and_role_revalidation(localcase,bad):
 c=localcase;d=deepcopy(c['data']);fact=d['facts'][0]
 if bad=='field_bool':fact['source_field']['span'][0]=True
 elif bad=='parent_negative':fact['parent_context']['span'][0]=-1
 elif bad=='following_reversed':fact['following_context']['span']=[len(c['page']['text'])+1,len(c['page']['text'])]
 elif bad=='following_after_EOF':fact['following_context']['span']=[len(c['page']['text'])+1]*2
 elif bad=='missing_model':d['source_documents'][0]['source_model_binding']['literal_source_label']['raw_text']='型号：ANOTHER'
 else:fact['value']['upper_literal']='231'
 spec=c['config'](d)
 with pytest.raises((ValueError,KeyError)):f.attach_reviewed_source_facts(c['root'],{91:[c['page']]},spec)

def test_scope_flags_are_preserved_as_qualifications_not_authority_to_approve(localcase):
 c=localcase;spec,pages=issue(c);p=pages[0]
 assert not f.reviewed_fact_receipts(p,all_pages=[])
 assert not f.reviewed_fact_receipts(p)
 assert f.reviewed_fact_receipts(p,all_pages=pages)[0].metadata()['fact_data']['parent_context']['raw_text']==c['data']['facts'][0]['parent_context']['raw_text']

@pytest.mark.parametrize('req,source,within',[('重复性(sd)（2g样品）：≤0.05%','重复性（sd）2g样品：0.05%；',True),
 ('重复性(sd)（10g）：≤0.01%','重复性（sd）10g样品：0.02%；',False)])
def test_sd_math_is_same_sample_metric_only_and_never_a_semantic_approval(req,source,within):
 result=compare_typed_values(parse_requirement(req),parse_sd_source_declaration(source))
 assert result['within_requested_bounds']is within and result['authority_issued']is False
 assert result['diagnostic_only']is True and result['no_response_or_verdict_issued']is True

@pytest.mark.parametrize('req,source',[('重复性(sd)（2g）：≤0.05%','重复性（sd）10g样品：0.01%；'),
 ('重复性(sd)（2g水样）：≤0.05%','重复性（sd）2g样品：0.05%；'),
 ('重复性(sd)（2g）：≤0.05%','重复性（sd）2g水样：0.05%；')])
def test_sd_sample_mass_or_specific_material_cannot_be_borrowed(req,source):
 assert compare_typed_values(parse_requirement(req),parse_sd_source_declaration(source))is None

@pytest.mark.parametrize('req',['温度分辨率：1℃','温度调节增量：1℃','环境温度：40-230℃','温度范围：40-230F',
 '控湿范围：40-95%','温度范围：40-230℃，具有报警功能','重复性(sd)（2000mg）：≤0.05%'])
def test_unknown_object_unit_or_extra_AND_is_not_silently_dropped(req):
 assert parse_requirement(req)is None

def test_range_compares_full_coverage_not_capacity_selection_or_unit_guess():
 req=parse_requirement('干燥温度范围：40-230℃');source={'kind':'drying_temperature_range','lower_literal':'40','upper_literal':'230','unit_dimension':'temperature_Celsius'}
 assert compare_typed_values(req,source)['within_requested_bounds']is True
 assert compare_typed_values(req,dict(source,lower_literal='41'))['within_requested_bounds']is False
 assert compare_typed_values(req,dict(source,unit_dimension='relative_humidity_percent'))is None
 assert compare_typed_values(req,dict(source,lower_literal=True))is None

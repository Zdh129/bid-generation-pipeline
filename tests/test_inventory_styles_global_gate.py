"""Historical and current inventory display bodies retain exact local authority."""
from copy import deepcopy
from pathlib import Path
import sys,pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'tests'),str(ROOT/'.deps')]
import bid_pipeline,inventory_fact_matching as matcher
from test_inventory_source_authority import pdf_bundle
from test_inventory_default_freeze import make_case
REQUEST='配套的一级验证标准液及硅油'


@pytest.mark.parametrize('style',['source_item_raw_v1','source_member_internal_linebreaks_to_space_v1'])
def test_both_exact_source_styles_freeze_with_all_raw_members_and_source_evidence(pdf_bundle,style):
 req,pages,current,freeze=make_case(pdf_bundle,REQUEST)
 candidate=next(c for p in pages for c in matcher.inventory_match_candidates(REQUEST,p,all_pages=pages,display_style=style))
 proof=matcher.inventory_match_receipt(candidate);assert matcher.replay_inventory_match(REQUEST,pages,proof,candidate['text'])
 row=deepcopy(current);row['offered_text']=candidate['text'];row['verified_source_claim']=deepcopy(proof)
 for e in row['evidence']+row['offered_components']:
  if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(proof)
 assert row['offered_source_text']==current['offered_source_text']
 for e,b in zip(row['evidence']+row['offered_components'],current['evidence']+current['offered_components']):
  assert {k:v for k,v in e.items()if k!='verified_source_claim'}=={k:v for k,v in b.items()if k!='verified_source_claim'}
 effective=freeze(row)['clauses'][0]['effective']
 assert effective['offered_text']==candidate['text']
 assert effective['offered_source_text']==current['offered_source_text']
 assert effective['verdict']==current['verdict']=='无偏离'
 assert len(effective['verified_source_claim']['local_inventory_group']['group']['items'])==7
 assert effective['machine_positive_authorization']['mode']=='validated_local_source_result'


def test_old_public_style_without_the_replayed_recipe_is_not_an_external_flag_exemption(pdf_bundle):
 req,pages,row,freeze=make_case(pdf_bundle,REQUEST);row=deepcopy(row)
 row['offered_text']='10NTU\n的一级验证标准液；硅油';row.pop('verified_source_claim')
 for e in row['evidence']+row['offered_components']:e.pop('verified_source_claim',None)
 row['source_claim_replay']={'approved':True};row['machine_positive_authorization']={'approved':True}
 with pytest.raises(ValueError):freeze(row)

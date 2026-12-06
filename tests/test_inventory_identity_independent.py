from pathlib import Path
from copy import deepcopy
import sys,pytest
R=Path(__file__).resolve().parents[1];B=R.parent
sys.path[:0]=[str(R/'tools'),str(R/'tests'),str(R/'.deps')]
from test_inventory_source_authority import raster_bundle,loaded,candidates
from inventory_source_facts import attach_inventory_source_facts,reviewed_inventory_groups
from inventory_fact_matching import inventory_match_candidates

@pytest.mark.parametrize('field,value',[('page',True),('page',1.0),('device_seq',7.0)])
def test_plain_raster_page_identity_is_strictly_typed_before_minting(raster_bundle,field,value):
 assert len(candidates('石英比色皿2只（规格：1cm）',loaded(raster_bundle)))==1
 pages,spec,_,_=raster_bundle;bad=deepcopy(pages);bad[0][field]=value
 with pytest.raises(ValueError):attach_inventory_source_facts(B,{7:bad},[spec])

@pytest.mark.parametrize('field,value',[('page',True),('page',1.0),('device_seq',7.0)])
def test_opaque_raster_capability_cannot_be_reused_under_changed_identity_type(raster_bundle,field,value):
 pages=loaded(raster_bundle);assert len(candidates('石英比色皿2只（规格：1cm）',pages))==1
 changed=dict(pages[0]);changed[field]=value
 assert not reviewed_inventory_groups(changed,all_pages=pages)
 assert not inventory_match_candidates({'device_seq':7,'text':'石英比色皿2只（规格：1cm）'},changed,all_pages=pages)

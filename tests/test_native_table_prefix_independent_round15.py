"""Same official prefix is reversible decoration of actually frozen row facts."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from project_sections import _configuration_response_prefix
from test_native_table_freeze_independent_round15 import native_case
from test_native_table_configuration_independent_round15 import manufacturer,REQS


def official(req,source):
    sources=[{'file':'official.pdf','page':1,'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest()}]
    return {'text':req,'needs_review':False,'sources':sources,'group_path':[{
        'group_id':'verified-official-group','group_kind':'configuration','raw_text':'配置清单',
        'needs_review':False,'sources':deepcopy(sources)}]}


@pytest.mark.parametrize('req',REQS)
def test_actual_frozen_native_fact_body_is_unchanged_when_same_official_group_prefix_is_added(native_case,req):
    build,freeze,source=native_case;effective=freeze(build(req))['clauses'][0]['effective'];before=deepcopy(effective)
    prefix,binding=_configuration_response_prefix(official(req,source),effective,effective['offered_text'],'配置清单6、 ',0)
    assert prefix=='配置清单6、 'and binding['basis']=='same_frozen_official_configuration_prefix_for_native_count_rows'
    assert binding['group_ids']==['verified-official-group']
    assert effective==before


@pytest.mark.parametrize('change',['pending','conflict','missing_marker','json_marker','reviewed_group',
    'wrong_official_source','wrong_group_kind','split','source_body','public_body','count_bool','count_float'])
def test_invalid_scope_or_unreplayed_or_non_integer_metadata_cannot_enable_prefix(native_case,change):
    build,freeze,source=native_case;row=freeze(build(REQS[0]))['clauses'][0]['effective'];param=official(REQS[0],source);part=0
    if change=='pending':row['verdict']='无证据待确认'
    elif change=='conflict':row['source_conflict']=True
    elif change=='missing_marker':row.pop('source_claim_replay')
    elif change=='json_marker':row['source_claim_replay']={'approved':True}
    elif change=='reviewed_group':param['group_path'][0]['needs_review']=True
    elif change=='wrong_official_source':param['sources'][0]['file']='other-official.pdf'
    elif change=='wrong_group_kind':param['group_path'][0]['group_kind']='technical'
    elif change=='split':part=1
    elif change=='source_body':row['offered_source_text']='主机\t2'
    elif change=='public_body':row['offered_text']='主机2台'
    else:
        row['verified_source_claim']['inventory_AND_graph'][0]['source_count']=True if change=='count_bool' else 1.0
        # Rehash the forged proof so the independent typed-quantity guard is
        # exercised beyond the superficial receipt-digest check.
        raw=json.dumps(row['verified_source_claim'],ensure_ascii=False,sort_keys=True,separators=(',',':'))
        row['source_claim_replay']['proof_sha256']=hashlib.sha256(raw.encode()).hexdigest()
    assert _configuration_response_prefix(param,row,row['offered_text'],'配置清单6、 ',part)==('',None)

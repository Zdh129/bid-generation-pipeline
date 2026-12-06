"""Native count receipt uses the same frozen official configuration prefix."""
from pathlib import Path
from copy import deepcopy
import hashlib,json,sys
import pytest

from project_sections import _configuration_response_prefix
from test_native_table_configuration_freeze_round15 import native_freeze
from test_source_table_configuration_round15 import native_table,REQUESTS


def official(req,source):
    sources=[{'file':'official.pdf','page':1,'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest()}]
    return {'text':req,'needs_review':False,'sources':sources,'group_path':[
        {'group_id':'real-official-configuration','group_kind':'configuration','raw_text':'配制清单',
         'needs_review':False,'sources':sources}]}


@pytest.mark.parametrize('req',REQUESTS)
def test_prefix_is_pure_decoration_after_real_local_freeze(native_freeze,req):
    build,freeze,source=native_freeze;row=build(req);effective=freeze(row)['clauses'][0]['effective']
    before=deepcopy(effective);p=official(req,source)
    prefix,binding=_configuration_response_prefix(p,effective,effective['offered_text'],'配制清单1、 ',0)
    assert prefix=='配制清单1、 ' and binding['source_table_proof_sha256']
    assert effective==before and effective['offered_text']==row['offered_text']
    assert effective['offered_source_text']==row['offered_source_text']


@pytest.mark.parametrize('change',['pending','conflict','confirmation','no_receipt','bare_bool','json_approved',
    'body','raw','classifier','count','native_cell','no_group','technical_group','wrong_official_sha','split'])
def test_plain_json_or_bad_graph_cannot_enable_configuration_decoration(native_freeze,change):
    req=REQUESTS[0];build,freeze,source=native_freeze;row=freeze(build(req))['clauses'][0]['effective']
    p=official(req,source);part=0
    if change=='pending':row['verdict']='无证据待确认'
    elif change=='conflict':row['source_conflict']=True
    elif change=='confirmation':row['needs_project_confirmation']=True
    elif change=='no_receipt':row.pop('source_claim_replay')
    elif change=='bare_bool':row['source_claim_replay']=True
    elif change=='json_approved':row['source_claim_replay']={'approved':True}
    elif change=='body':row['offered_text']='主机2台'
    elif change=='raw':row['offered_source_text']='主机\t2'
    elif change=='classifier':row['verified_source_claim']['source_classifier']='台'
    elif change=='count':row['verified_source_claim']['inventory_AND_graph'][0]['source_count_raw']='2'
    elif change=='native_cell':row['verified_source_claim']['inventory_AND_graph'][0]['native_row']['cells'][2]['text']='2'
    elif change=='no_group':p['group_path']=[]
    elif change=='technical_group':p['group_path'][0]['group_kind']='technical'
    elif change=='wrong_official_sha':p['sources']=[{**p['sources'][0],'source_sha256':'0'*64}]
    else:part=1
    assert _configuration_response_prefix(p,row,row['offered_text'],'配制清单1、 ',part)==('',None)

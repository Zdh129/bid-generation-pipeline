"""Display changes only verified member linebreaks; preserve source graphs."""
from copy import deepcopy
from pathlib import Path
import hashlib, importlib.util, json, sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'tools'),str(ROOT/'.deps')]
import inventory_fact_matching as matcher
from test_inventory_source_authority import pdf_bundle,loaded
from test_inventory_default_freeze import make_case

REQUEST='配套的一级验证标准液及硅油'

def new_candidate(pages,style=None):
    kwargs={'display_style':style}if style else{}
    return [c for p in pages for c in matcher.inventory_match_candidates(REQUEST,p,all_pages=pages,**kwargs)][0]

def test_complete_item_internal_linebreak_normalization_and_source_graph(pdf_bundle):
    pages=loaded(pdf_bundle);c=new_candidate(pages);proof=matcher.inventory_match_receipt(c)
    assert c['text']=='10NTU 的一级验证标准液；硅油'
    assert proof['raw_quote'].count('10NTU\n的一级验证标准液')==1
    assert proof['public_member_parts'][0]['raw_quote']=='10NTU\n的一级验证标准液'
    assert len(proof['local_inventory_group']['group']['items'])==7
    assert proof['public_body_is_contiguous_source_quote']is False
    rule=proof['public_display_rule'];assert rule['version']=='source_member_internal_linebreaks_to_space_v1'
    change=rule['changes'];assert len(change)==1 and change[0]['source_raw']=='\n'and change[0]['public_replacement']==' '
    original=pages[1]['text'];a,b=change[0]['source_span'];assert original[a:b]=='\n'
    assert matcher.replay_inventory_match(REQUEST,pages,proof,c['text'])

def test_historical_raw_style_still_exactly_replays(pdf_bundle):
    pages=loaded(pdf_bundle);c=new_candidate(pages,'source_item_raw_v1');proof=matcher.inventory_match_receipt(c)
    assert c['text']=='10NTU\n的一级验证标准液；硅油'
    assert 'public_display_rule'not in proof
    assert matcher.replay_inventory_match(REQUEST,pages,proof,c['text'])

@pytest.mark.parametrize('change',['drop_rule','version','source_span','source_text','replacement','number','unit','part','raw_group'])
def test_forged_display_or_missing_edit_graph_does_not_replay(pdf_bundle,change):
    pages=loaded(pdf_bundle);c=new_candidate(pages);proof=deepcopy(matcher.inventory_match_receipt(c))
    if change=='drop_rule':proof.pop('public_display_rule')
    elif change=='version':proof['public_display_rule']['version']='ignore_all_whitespace'
    elif change=='source_span':proof['public_display_rule']['changes'][0]['source_span'][0]=True
    elif change=='source_text':proof['public_display_rule']['changes'][0]['source_raw']=' '
    elif change=='replacement':proof['public_display_rule']['changes'][0]['public_replacement']=''
    elif change=='number':proof['claimed_body']=proof['claimed_body'].replace('10NTU','1NTU')
    elif change=='unit':proof['claimed_body']=proof['claimed_body'].replace('NTU','ntu')
    elif change=='part':proof['public_member_parts'][0]['raw_quote']='一级验证标准液'
    elif change=='raw_group':proof['raw_quote']='cropped basic group'
    assert not matcher.replay_inventory_match(REQUEST,pages,proof,proof['claimed_body'])

@pytest.mark.parametrize('raw,expected',[
    ('12mm\r\n（标配）','12mm （标配）'),('12mm\n\n（标配）','12mm （标配）'),
    ('A\n B','A  B'),('A \nB','A  B'),('\nA\n','\nA\n'),
    ('1cm石英比色皿2只','1cm石英比色皿2只'),('4 节碱性电池','4 节碱性电池'),
    ('0.1mg；pH±0.002pH','0.1mg；pH±0.002pH')])
def test_pure_display_changes_no_other_source_character(raw,expected):
    body,edits=matcher._member_display([{'raw_quote':raw,'span':[10,10+len(raw)]}],'source_member_internal_linebreaks_to_space_v1')
    assert body==expected
    for edit in edits:
        a,b=edit['source_span'];assert raw[a-10:b-10]==edit['source_raw']and set(edit['source_raw'])<={'\r','\n'}

def test_real_default_judge_and_freeze_use_new_display_only(pdf_bundle):
    req,pages,row,freeze=make_case(pdf_bundle,REQUEST)
    assert row['verdict']=='无偏离'and row['offered_text']=='10NTU 的一级验证标准液；硅油'
    assert '10NTU\n的一级验证标准液'in row['offered_source_text']
    assert row['verified_source_claim']['public_display_rule']['version']=='source_member_internal_linebreaks_to_space_v1'
    assert freeze()['clauses'][0]['effective']['offered_text']==row['offered_text']

@pytest.mark.parametrize('change',['rule','parts','body','all_removed'])
def test_real_freeze_rejects_fully_mounted_display_forgery(pdf_bundle,change):
    req,pages,row,freeze=make_case(pdf_bundle,REQUEST);row=deepcopy(row);proof=deepcopy(row['verified_source_claim'])
    if change=='rule':proof['public_display_rule']['changes'][0]['source_span'][0]=False
    elif change=='parts':proof['public_member_parts'].pop()
    elif change=='body':row['offered_text']='一级验证标准液；硅油';proof['claimed_body']=row['offered_text']
    row['verified_source_claim']=deepcopy(proof)
    for e in row['evidence']+row['offered_components']:
        if e.get('verified_source_claim'):e['verified_source_claim']=deepcopy(proof)
    if change=='all_removed':
        row.pop('verified_source_claim')
        for e in row['evidence']+row['offered_components']:e.pop('verified_source_claim',None)
    with pytest.raises(ValueError):freeze(row)

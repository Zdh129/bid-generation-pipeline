"""Isolated independent native PDF peer-scope tests; production stays frozen."""
from copy import deepcopy
import hashlib
import importlib.util
from pathlib import Path
import sys
import pymupdf
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from source_claims import attest_source_page
import named_properties as module
REQ='具USB接口，可导出数据'
USB='具USB接口，支持外接U盘存储及传输实验数据'
ITEMS=['单孔架','手动四连架','自动八连架','薄膜样品架','试管架','1cm比色架','5cm比色架']
OPTIONAL='根据用户的要求可选配'+'、'.join(ITEMS)+'等'


@pytest.fixture
def pdf_page(tmp_path):
    count=0
    def make(prefix='',optional=OPTIONAL,usb=USB,usb_x=60,next_x=60,next_peer=True,bullet=True):
        nonlocal count
        count+=1;path=tmp_path/f'peer-{count}.pdf'
        with pymupdf.open()as pdf:
            page=pdf.new_page(width=1000,height=1200);y=40
            # A custom embedded Base14 buffer preserves U+2022 in native text.
            # Direct Base14 insert_text maps this character to U+00B7 instead.
            page.insert_font(fontname='bullet',fontbuffer=pymupdf.Font('helv').buffer)
            for text in ['投标型号：LOCAL-MODEL']+([prefix]if prefix else[])+['仪器特点']:
                page.insert_text((60,y),text,fontname='china-s',fontsize=9);y+=20
            lines=[(60,optional,True),(usb_x,usb,bullet)]
            if next_peer:lines.append((next_x,'可断电保存测量参数和数据，方便用户使用',True))
            for x,text,has_bullet in lines:
                if has_bullet:page.insert_text((x,y),'•',fontname='bullet',fontsize=9)
                page.insert_text((x+12,y),text,fontname='china-s',fontsize=9);y+=20
            pdf.save(path)
        with pymupdf.open(path)as pdf:raw=pdf[0].get_text()
        return attest_source_page({'file':path.name,'source_file':path.name,'source_path':str(path),
            'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'device_seq':91,'kind':'confirm','page':1,
            'text':raw,'source':'recognition_import','verification_status':'auto_passed','needs_review':False})
    return make


def test_portable_fixture_preserves_actual_unicode_peer_bullet(pdf_page):
    page=pdf_page()
    assert page['text'].count('\u2022')==3
    assert '\u00b7' not in page['text']


def test_complete_local_optional_objects_do_not_qualify_an_independent_usb_peer(pdf_page):
    page=pdf_page();candidate=module.named_property_candidates(REQ,page,all_pages=[page])[0]
    proof=module.named_property_receipt(candidate)
    assert candidate['text']==REQ and proof['raw_quote'].replace(' ','')==USB
    scope=proof['parent_scope_disambiguations'][0]
    assert [item['atom']for item in scope['all_original_optional_items']]==ITEMS
    assert scope['does_not_make_accessories_standard_or_supplied']is True
    assert scope['does_not_reset_parent_scope']is True
    assert page['text'][slice(*scope['optional_operator_source_span'])]=='可选配'
    assert proof['native_peer_geometry']['native_and_local_page_compact_text_exact']is True
    for item in scope['all_original_optional_items']:assert page['text'][slice(*item['span'])]==item['raw_quote']
    assert module.replay_named_property(REQ,[page],proof,REQ)


@pytest.mark.parametrize('change',[
    {'prefix':'以下均为选配：'},{'prefix':'以下功能不提供：'},{'prefix':'招标参数：'},
    {'prefix':'典型数据：'},{'prefix':'样品条件：指定样品'},
    {'optional':'根据用户的要求可选配如下功能：'},
    {'usb':'可选配USB接口，支持外接U盘存储及传输实验数据'},
    {'usb_x':90},{'next_x':90},{'next_peer':False},{'bullet':False},
    {'usb':'具USB接口'},{'usb':'支持外接U盘存储及传输实验数据'},
    {'usb':USB+'；仅当另购模块时可用'},
    {'optional':OPTIONAL.removesuffix('等')},
    {'optional':'根据用户的要求可选配以下功能架、所有后续功能架等'},
])
def test_fifteen_real_parent_object_condition_or_native_level_failures_stay_unapproved(pdf_page,change):
    page=pdf_page(**change)
    assert not module.named_property_candidates(REQ,page,all_pages=[page])


def test_saved_bbox_or_json_optional_flag_cannot_rewrite_native_content_or_mask_parent(pdf_page):
    page=pdf_page();candidate=module.named_property_candidates(REQ,page,all_pages=[page])[0]
    proof=module.named_property_receipt(candidate)
    for field in ['native_peer_geometry','parent_scope_disambiguations','property_graph']:
        fake=deepcopy(proof);fake[field]={}if isinstance(fake[field],dict)else[]
        assert not module.replay_named_property(REQ,[page],fake,REQ)
    changed=dict(page,text=page['text'].replace('可选配','标配'),native_peer_geometry={'approved':True},local_optional=True)
    assert not module.named_property_candidates(REQ,changed,all_pages=[changed])
    bare=dict(page,_local_source_page_receipt=str(page['_local_source_page_receipt']))
    assert not module.named_property_candidates(REQ,bare,all_pages=[bare])
    fake=deepcopy(proof);fake['parent_scope_disambiguations'][0]['all_original_optional_items'].pop()
    assert not module.replay_named_property(REQ,[page],fake,REQ)


def test_peer_usb_profile_does_not_approve_supply_or_unrelated_raster_properties(pdf_page):
    page=pdf_page()
    for req in ['随设备提供U盘1个','LCD显示屏','光度范围0~200%T','标配1cm比色架1个','比色皿2个']:
        assert not module.named_property_candidates(req,page,all_pages=[page])

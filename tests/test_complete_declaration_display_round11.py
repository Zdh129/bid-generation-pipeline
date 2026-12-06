"""Physical complete-declaration binding and reversible display-only decoration."""
from copy import deepcopy
import hashlib
from pathlib import Path
import sys

import pymupdf
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from source_claims import attest_source_page
from judge_deviations import judge_one
from bid_pipeline import _complete_declaration_display_binding
from project_sections import _complete_declaration_response_prefix


def make_complete_case(tmp_path,following='2.强制对流方式。'):
    text='双层门结构，内门采用钢化玻璃，外门采用磁性胶条。'
    raw='技术参数：\n1.'+text+'\n'+following
    path=tmp_path/'confirm.pdf'
    with pymupdf.open() as pdf:
        page=pdf.new_page();page.insert_text((40,50),raw,fontname='china-s',fontsize=9);pdf.save(path)
    source={'file':'official.pdf','source_sha256':'e'*64,'page':1}
    parameter={'id':'unrelated-project-id','device_seq':91,'device':'仪器','param_n':1,'n':1,
        'star':False,'text':text,'needs_review':False,'sources':[source],
        'child_explicit_number':True,'child_number_raw':'1.',
        'group_path':[{'group_id':'reviewed-group','group_kind':'technical','first_child':True,
            'raw_text':'技术参数：','needs_review':False,'sources':[source]}]}
    page=attest_source_page({'file':path.name,'source_file':'d91/'+path.name,'source_path':str(path),
        'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'device_seq':91,'page':1,
        'kind':'confirm','source':'native_text','verification_status':'auto_passed','needs_review':False,'text':raw})
    judgement=judge_one(parameter,[page],[])
    return parameter,judgement,page


@pytest.fixture
def complete_case(tmp_path):
    return make_complete_case(tmp_path)


def test_local_binding_retains_exact_parent_declaration_and_following_spans(complete_case):
    parameter,judgement,page=complete_case;before=deepcopy(judgement)
    proof=_complete_declaration_display_binding(parameter,judgement,[page])
    assert judgement==before and proof
    assert page['text'][slice(*proof['source_span'])]==proof['raw_quote']
    assert page['text'][slice(*proof['source_body_span'])]==proof['source_body_raw']
    for key in ('parent_context','following_boundary'):
        assert page['text'][slice(*proof[key]['span'])]==proof[key]['text']
    judgement['source_display_binding']=proof
    body=judgement['offered_text'];prefix='技术参数：1. '
    result,binding=_complete_declaration_response_prefix(parameter,judgement,body,prefix,0)
    assert result==prefix and binding
    assert judgement['offered_text']==body and result+body==prefix+body
    assert _complete_declaration_response_prefix(parameter,judgement,body,'1. ',0)==('',None)


@pytest.mark.parametrize('change',['plain_receipt','kind','device','text','source_role','quote','suffix','parent'])
def test_binding_requires_current_local_whole_declaration_and_scope(complete_case,change):
    parameter,judgement,page=deepcopy(complete_case)
    if change=='plain_receipt':page['_local_source_page_receipt']=str(page['_local_source_page_receipt'])
    elif change=='kind':page['kind']='brochure'
    elif change=='device':page['device_seq']=92
    elif change=='text':page['text']+='\n仅供参考'
    elif change=='source_role':page['source_column']='required'
    elif change=='quote':judgement['evidence'][0]['snippet']='另一字段'
    elif change in ('suffix','parent'):
        page['text']=('本页仅供参考：\n' if change=='parent' else '')+page['text']
        if change=='suffix':page['text']=page['text'].replace('。\n2.', '。（选配）\n2.')
        page=attest_source_page(page)
    assert _complete_declaration_display_binding(parameter,judgement,[page]) is None


@pytest.mark.parametrize('following,expected',[
    ('4.2 TDS：0.01mg/L',True),('50.0N继续说明',False),('1.2 kg载荷条件',False),
    ('仅用于特定样品',False),('测试条件：仅在20℃条件下',False),
])
def test_following_field_ordinal_is_explicit_and_never_a_decimal_value(tmp_path,following,expected):
    parameter,judgement,page=make_complete_case(tmp_path,following)
    # This guard tests display binding independently of an upstream proposed status.
    judgement.update(verdict='无偏离',needs_project_confirmation=False)
    assert bool(_complete_declaration_display_binding(parameter,judgement,[page])) is expected

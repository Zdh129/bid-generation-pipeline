"""Independent source-domain and one-way-bound display guards against the installed production helper."""
from copy import deepcopy
import hashlib
import importlib.util
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'tools')]
from test_feature_binding_independent_round11 import local_pages
from source_claims import attest_source_page
import supported_normalization as helper


def source(body,parent=''):
    return parent+'\n型号：MODEL-A\n1、'+body+'\n2、其他参数：明确'


def prior(page,body,**changes):
    e={k:page[k]for k in ('file','page','kind','source_file','source_path','source_sha256')}
    return dict({'verdict':'无偏离','source_conflict':False,'needs_project_confirmation':False,
        'offered_text':body,'offered_source_text':body,'evidence':[dict(e,snippet=body)]},**changes)


@pytest.mark.parametrize('req,body',[
    ('核心容量：不小于150L','核心容量：150L'),('夹具板到达顶部距离：≥345mm','夹具板到达顶部距离：345mm'),
    ('额定功率：≥3.0kw','额定功率：3.0kw'),('内容积：不低于250L','内容积：250L'),
    ('典型线性偏差：≤0.06mg','典型线性偏差：0.06mg'),('重复性（典型值）：≤7mg','重复性（典型值）：7mg'),
    ('典型稳定时间：不超过1.5 S','典型稳定时间：1.5 S'),
    ('典型重复性（5%载荷）：≤0.08mg','典型重复性（5%载荷）：0.08mg'),
])
def test_same_literal_relation_is_one_way_with_all_source_domain_atoms(local_pages,req,body):
    page=local_pages.page(source(body));candidate=helper.normalization_candidates(req,page)[0]
    proof=helper.normalization_receipt(candidate);graph=proof['semantic_graph']
    assert graph['type']=='same_literal_point_to_nonstrict_boundary'and proof['semantic_approval']is False
    assert graph['source_relation']=='='and graph['target_relation']in {'>=','<='}
    assert graph['source_value_literal']==graph['target_value_literal']and graph['source_unit_literal']==graph['target_unit_literal']
    assert proof['raw_quote']==proof['source_body_before_normalization']==body
    if '典型'in body:
        assert '典型'in candidate['text']and graph['bound_scope']=='same_declared_typical_metric'
        assert graph['no_general_or_worst_case_guarantee']is True
    old=prior(page,body);result=helper.normalize_supported_result(req,[page],old)
    assert result['verdict']==old['verdict']and result['offered_text']==req and result['offered_source_text']==body
    assert helper.replay_supported_normalization(req,[page],proof,req,old)


@pytest.mark.parametrize('req,body',[
    ('核心容量：≥150L','核心容量：149L'),('核心容量：≥150L','核心容量：150.0L'),
    ('最大称量：≥80g','最大称量：81g'),('核心容量：≥150L','核心容量：150l'),
    ('额定功率：≥3.0kW','额定功率：3.0kw'),('典型稳定时间：≤1.5s','典型稳定时间：1.5S'),
    ('内容积：≥150L','核心容量：150L'),('内容积：≥150L','内容积：不超过150L'),
    ('内容积：≤150L','内容积：不小于150L'),('内容积：>150L','内容积：150L'),
    ('内容积：<150L','内容积：150L'),('线性偏差：≤0.06mg','典型线性偏差：0.06mg'),
    ('重复性（典型值）：≤7mg','重复性（最坏值）：7mg'),
    ('典型重复性（10%载荷）：≤0.08mg','典型重复性（5%载荷）：0.08mg'),
    ('典型重复性：≤0.08mg','典型重复性（5%载荷）：0.08mg'),
    ('内容积：≥150L','内容积：150L，仅适用样品A'),
])
def test_actual_literal_object_relation_and_qualifier_cannot_be_rewritten(local_pages,req,body):
    assert not helper.normalization_candidates(req,local_pages.page(source(body)))


@pytest.mark.parametrize('parent',['示例参数：','样例数据：','以下参数均为示例：','本页参数均为样例：',
    '典型数据：','样品条件：粉末A','载荷条件：5%','以下均不提供：','可选配置：','要求值：','招标参数：'])
def test_parent_role_and_domain_cannot_be_cleared_by_an_intermediate_heading(local_pages,parent):
    page=local_pages.page(source('核心容量：150L',parent+'\n技术参数：'))
    assert not helper.normalization_candidates('核心容量：≥150L',page)


@pytest.mark.parametrize('change',[{'verdict':'无证据待确认'},{'verdict':'负偏离'},
    {'needs_review':True},{'needs_project_confirmation':True},{'source_conflict':True},{'evidence':[]}])
def test_no_pending_or_negative_upgrade_or_uncited_source_application(local_pages,change):
    req='核心容量：≥150L';body='核心容量：150L';page=local_pages.page(source(body));old=prior(page,body,**change)
    assert helper.normalize_supported_result(req,[page],old)is old


def test_opaque_local_source_and_unique_original_source_member_are_required(local_pages):
    req='内容积：≥250L';body='内容积：250L';page=local_pages.page(source(body));other=local_pages.page(source(body))
    candidate=helper.normalization_candidates(req,page)[0];proof=helper.normalization_receipt(candidate);old=prior(page,body)
    assert helper.normalize_supported_result(req,[other],old)is old
    assert not helper.replay_supported_normalization(req,[other],proof,req,old)
    for altered in [dict(page,_local_source_page_receipt=str(page['_local_source_page_receipt'])),
        dict(page,source_column=False),dict(page,device_seq=True),dict(page,page=True),dict(page,page=2),
        dict(page,text=page['text']+'\n不提供'),dict(page,source_sha256='0'*64)]:
        assert not helper.normalization_candidates(req,altered)
    assert helper.normalization_receipt(dict(candidate,_verified_supported_normalization_receipt=str(candidate['_verified_supported_normalization_receipt'])))is None
    deviation=attest_source_page(dict(page,file='required偏离表.pdf'))
    assert not helper.normalization_candidates(req,deviation)


@pytest.mark.parametrize('field',['value','unit','direction','scope','domain_type','approval_type','span_type'])
def test_forged_proof_graph_and_authority_types_cannot_pass_replay(local_pages,field):
    req='典型重复性：≤0.01mg';page=local_pages.page(source('典型重复性：0.01mg'))
    proof=deepcopy(helper.normalization_receipt(helper.normalization_candidates(req,page)[0]))
    if field=='value':proof['semantic_graph']['source_value_literal']='0.001'
    elif field=='unit':proof['semantic_graph']['source_unit_literal']='g'
    elif field=='direction':proof['semantic_graph']['target_relation']='>='
    elif field=='scope':proof['semantic_graph']['bound_scope']='general_or_worst_case'
    elif field=='domain_type':proof['semantic_graph']['no_general_or_worst_case_guarantee']=1
    elif field=='approval_type':proof['semantic_approval']=0
    else:proof['parent_context']['span'][0]=False
    assert not helper.replay_normalization(req,[page],proof,req)


def test_compound_power_and_memory_fields_keep_all_other_atoms_and_wrapped_original_word(local_pages):
    body='工作条件：电源电压100-240V，频率50-60Hz，功率消耗45W。';req=body.replace('功率消耗45','功率消耗≤45')
    page=local_pages.page(source(body));assert helper.normalization_candidates(req,page)
    assert not helper.normalization_candidates(req.replace('100-240','110-240'),page)
    memory='附加功能：数显限温器，传感器偏差修正，温度过冲自整定，内部参数锁定，断电参数\n记忆内容积：230L。'
    req=memory.replace('\n','').replace('内容积：230','内容积：≥230');page=local_pages.page(source(memory))
    proof=helper.normalization_receipt(helper.normalization_candidates(req,page)[0])
    assert any(p['raw_text']=='断电参数\n记忆'for p in proof['parts'])
    for changed in [memory.replace('参数\n记忆','参数\n另项：记忆'),memory.replace('数显限温器，',''),memory+'\n仅适用样品A']:
        assert not helper.normalization_candidates(req,local_pages.page(source(changed)))


@pytest.fixture
def native_source(tmp_path):
    import pymupdf
    counter=0
    def make(extra_value=None,grid=True,move_value=False,two_models=False):
        nonlocal counter;counter+=1;path=tmp_path/f'native-independent-{counter}.pdf'
        with pymupdf.open()as pdf:
            p=pdf.new_page(width=440,height=260)
            if grid:
                for y in [40,70,100,130]:p.draw_line((20,y),(420,y))
                for x in [20,180,420]:p.draw_line((x,40),(x,130))
            for x,y,text in [(30,60,'型号'),(230,60,'MODEL-A'),(30,90,'内容积'),(230,120 if move_value else 90,'230L'),(30,120,'隔板层数'),(230,120,'17')]:
                p.insert_text((x,y),text,fontname='china-s',fontsize=10)
            if extra_value:p.insert_text((330,90),extra_value,fontname='china-s',fontsize=10)
            if two_models:p.insert_text((330,60),'MODEL-B',fontname='china-s',fontsize=10)
            pdf.save(path)
        with pymupdf.open(path)as pdf:text=pdf[0].get_text()
        return attest_source_page({'file':path.name,'source_file':path.name,'source_path':str(path),
            'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'device_seq':91,'kind':'brochure',
            'page':1,'text':text,'verification_status':'auto_passed','needs_review':False})
    return make


def test_native_table_requires_actual_original_cell_same_row_single_model_and_whole_native_text(native_source):
    req='内容积：不小于230L';page=native_source();c=helper.normalization_candidates(req,page)[0];p=helper.normalization_receipt(c)
    assert p['physical_field_binding']['basis']=='fresh_native_PDF_single_model_ruled_cell'
    assert helper.replay_normalization(req,[page],p,req)
    for change in [dict(extra_value='250L'),dict(two_models=True),dict(grid=False),dict(move_value=True)]:
        assert not helper.normalization_candidates(req,native_source(**change))
    changed=attest_source_page(dict(page,text=page['text'].replace('230L','231L'),native_cell_approved=True))
    assert not helper.normalization_candidates('内容积：不小于231L',changed)
    false=deepcopy(p);false['physical_field_binding']['value_bbox_pt'][0]+=2
    assert not helper.replay_normalization(req,[page],false,req)

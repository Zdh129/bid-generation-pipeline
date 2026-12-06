"""Independent finite-property graphs and complete original-source scopes."""
from copy import deepcopy
import hashlib
import importlib.util
import os
from pathlib import Path
import sys

import pymupdf
import pytest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
if (ROOT/'tools/named_properties.py').is_file() and os.environ.get('NAMED_PROPERTIES_TEST_TARGET')!='staged':
    import named_properties as named
else:
    staged=ROOT.parent/'测试记录/95分优化/命名能力路线/staged/named_properties.py'
    spec=importlib.util.spec_from_file_location('independent_staged_named_properties',staged)
    named=importlib.util.module_from_spec(spec);spec.loader.exec_module(named)
from source_claims import attest_source_page

SINGLE='采用至高性能的单模块传感器（量程200g，0.1mg）确保称量结果的准确性，创新的悬挂式秤盘，通过降低热量对称量单元产生的影响'
LEVEL='水平控制系统：当仪器不处于水平状态时，及时提醒操作人员，确保准确的测定结果；'
REAR='采用高分辨率封闭的后置式传感器，便于传感器散热，实现称量稳定，也能防止样品进入天平内部'
SHELL='全金属外壳，防止刺激性化学物质对传感器的影响，耐腐蚀'
REAR_REQ='采用封闭的后置式传感器，实现传感器散热和称量稳定，防止样品进入天平内部'
SHELL_REQ='耐腐蚀外壳，防止刺激性化学物质对传感器的影响'
CASES=[('单模块传感器',SINGLE),('水平控制系统',LEVEL),(REAR_REQ,REAR),(SHELL_REQ,SHELL)]


@pytest.fixture
def pages(tmp_path):
    counter=0
    def create(texts,seq=91,name=None):
        nonlocal counter
        counter+=1;path=tmp_path/(name or f'local-{counter}.pdf')
        with pymupdf.open()as pdf:
            for text in texts:
                page=pdf.new_page();page.insert_text((40,50),text,fontname='china-s',fontsize=8)
            pdf.save(path)
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        return [attest_source_page({'file':path.name,'source_file':path.name,'source_path':str(path),
            'source_sha256':digest,'device_seq':seq,'kind':'confirm','page':i+1,'text':text,
            'source':'recognition_import','verification_status':'auto_passed','needs_review':False})
            for i,text in enumerate(texts)]
    return create


def native(source):return '设备型号：LOCAL-MODEL\n1、'+source+'\n2、其他参数：明确'


@pytest.mark.parametrize('req,source',CASES)
def test_closed_named_graph_retains_all_raw_atoms_and_source_conditions(pages,req,source):
    corpus=pages([native(source)]);candidate=named.named_property_candidates(req,corpus[0],all_pages=corpus)[0]
    proof=named.named_property_receipt(candidate)
    assert proof['raw_quote']==source
    assert corpus[0]['text'][slice(*proof['source_span'])]==source
    for atom in proof['requested_atom_AND_links']:
        assert corpus[0]['text'][slice(*atom['span'])]==atom['raw_quote']
    assert named.replay_named_property(req,corpus,proof,candidate['text'])
    if req=='单模块传感器':
        assert candidate['text']=='单模块传感器'
        assert proof['public_projection_type']=='named_component_exists'
        assert '200g'in proof['raw_quote']and'0.1mg'in proof['raw_quote']
        assert proof['property_graph']['actual_parameters']=={'range_g':'200','unlabelled_mass_value_mg':'0.1'}
    elif req=='水平控制系统':
        assert candidate['text']=='水平控制系统'
        assert proof['public_projection_type']=='named_component_exists'
        assert '当仪器不处于水平状态时'in proof['raw_quote']
        assert '及时提醒操作人员'in proof['raw_quote']and'自动调平'not in candidate['text']
        assert proof['all_source_conditions_retained']==['当仪器不处于水平状态时']
        assert proof['condition_semantics']==[{'text':'当仪器不处于水平状态时',
            'type':'activation_trigger','does_not_limit_named_system_existence':True}]
    elif req==REAR_REQ:
        assert '便于传感器散热'in candidate['text']
        assert len(proof['property_graph']['effects'])==3
        assert proof['source_extra']['resolution_description']=='高分辨率'
        assert '高分辨率'in proof['raw_quote']
    else:
        assert proof['source_extra']['material']=='全金属'
        assert proof['source_extra']['corrosion_inferred_from_material']is False
        assert proof['property_graph']['property']=='耐腐蚀'


@pytest.mark.parametrize('parent',['可选配置：','以下均不具备：','未提供：','本页仅供参考：','招标参数：','要求值：','其他型号：'])
def test_parent_scope_or_required_role_cannot_issue_named_graph(pages,parent):
    for req,source in CASES:
        corpus=pages([parent+'\n技术参数：\n'+native(source)])
        assert not named.named_property_candidates(req,corpus[0],all_pages=corpus)


@pytest.mark.parametrize('source',[SINGLE+'（典型值）',SINGLE+'，仅用于指定样品',
    SINGLE+'，可选配',SINGLE.replace('单模块','多模块'),SINGLE.replace('传感器（','传感器未提供（')])
def test_sensor_graph_does_not_detach_sample_typical_optional_or_negative_qualifiers(pages,source):
    corpus=pages([native(source)])
    assert not named.named_property_candidates('单模块传感器',corpus[0],all_pages=corpus)


@pytest.mark.parametrize('source',[LEVEL.replace('及时提醒操作人员','自动调平'),
    LEVEL.replace('水平控制系统：','未提供水平控制系统：'),
    LEVEL.rstrip('；')+'，仅限维护演示',LEVEL.replace('当仪器不处于水平状态时','当仪器处于水平状态时'),
    '仅当仪器不处于水平状态时才配备水平控制系统',
    '水平控制系统：只有在指定样品条件下才支持该系统'])
def test_level_trigger_is_not_absence_and_does_not_imply_guidance_or_automatic_leveling(pages,source):
    corpus=pages([native(source)])
    assert not named.named_property_candidates('水平控制系统',corpus[0],all_pages=corpus)


@pytest.mark.parametrize('source',[REAR.replace('便于传感器散热，',''),REAR.replace('实现称量稳定，',''),
    REAR.replace('，也能防止样品进入天平内部',''),REAR.replace('防止样品进入天平内部','防止样品进入外壳'),
    REAR.replace('便于传感器散热','由支架便于传感器散热'),REAR+'，仅在特定条件下'])
def test_sensor_requires_all_three_same_object_links_with_original_predicate_strength(pages,source):
    corpus=pages([native(source)])
    assert not named.named_property_candidates(REAR_REQ,corpus[0],all_pages=corpus)


@pytest.mark.parametrize('source',['全金属外壳',SHELL.replace('，耐腐蚀',''),
    SHELL.replace('传感器','显示屏'),SHELL.replace('刺激性化学物质','热量'),SHELL+'（选配）'])
def test_full_metal_does_not_infer_corrosion_chemical_resistance_or_protected_object(pages,source):
    corpus=pages([native(source)])
    assert not named.named_property_candidates(SHELL_REQ,corpus[0],all_pages=corpus)


@pytest.mark.parametrize('req,source',CASES)
def test_same_device_additional_related_declaration_requires_reconciliation(pages,req,source):
    first=pages([native(source)]);opposite=pages([native('不提供'+source)])
    assert not named.named_property_candidates(req,first[0],all_pages=first+opposite)
    unrelated=pages([native('不提供'+source)],seq=92)
    assert named.named_property_candidates(req,first[0],all_pages=first+unrelated)


def test_local_identity_and_opaque_receipt_cannot_be_replaced_by_api_json(pages):
    corpus=pages([native(SINGLE)]);page=corpus[0]
    candidate=named.named_property_candidates('单模块传感器',page,all_pages=corpus)[0]
    proof=named.named_property_receipt(candidate)
    for change in [{'_local_source_page_receipt':str(page['_local_source_page_receipt'])},
        {'source_column':'offered'},{'offered_column':True},{'kind':'brochure'},{'device_seq':92},
        {'page':True},{'source_sha256':'0'*64},{'text':page['text']+'\n未提供'}]:
        changed=dict(page,**change)
        assert not named.named_property_candidates('单模块传感器',changed,all_pages=[changed])
        assert not named.replay_named_property('单模块传感器',[changed],proof,candidate['text'])
    assert named.named_property_receipt(dict(candidate,text='单模块传感器（量程500g）'))is None
    assert named.named_property_receipt(dict(candidate,_verified_named_property_receipt=str(candidate['_verified_named_property_receipt'])))is None
    altered=deepcopy(proof);altered['all_source_conditions_retained']=[];altered['property_graph']['architecture']='多模块'
    assert not named.replay_named_property('单模块传感器',corpus,altered,candidate['text'])


def test_adjacent_model_page_may_establish_document_identity_without_inventing_project_model(pages):
    corpus=pages(['设备型号：LOCAL-MODEL\n1、正常参数：明确','2、'+LEVEL+'\n3、其他参数：明确'])
    candidate=named.named_property_candidates('水平控制系统',corpus[1],all_pages=corpus)[0]
    proof=named.named_property_receipt(candidate)
    assert proof['source_model_context']['source_model_declaration']['page']==1
    assert proof['source_model_context']['not_project_model_confirmation']is True
    assert named.replay_named_property('水平控制系统',corpus,proof,candidate['text'])


@pytest.mark.parametrize('parent',['以下均为选配：','以下均不提供：','本节仅供参考：','招标参数：'])
def test_parent_restriction_on_model_page_cannot_escape_at_the_next_page(pages,parent):
    corpus=pages(['设备型号：LOCAL-MODEL\n1、正常参数：明确\n2、'+parent,
                  '3、'+LEVEL+'\n4、其他参数：明确'])
    assert not named.named_property_candidates('水平控制系统',corpus[1],all_pages=corpus)


def test_no_real_offered_column_receipt_means_native_deviation_table_stays_unapproved(pages):
    source='数据传输接口：1个A型USB接口，1个B型USB接口，1个以太网接口，支持数据导出及网络连接'
    req='配备USB接口及以太网接口，支持数据导出及网络连接'
    corpus=pages([native(source)],name='本地技术偏离表.pdf')
    assert not named.named_property_candidates(req,corpus[0],all_pages=corpus)
    forged=dict(corpus[0],offered_column=True,source_column='offered',approved=True,
        _verified_offered_column_receipt={'approved':True})
    assert not named.named_property_candidates(req,forged,all_pages=[forged])

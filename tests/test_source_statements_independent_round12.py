"""Independent whole-statement grammar, local authority and freeze guards."""
from copy import deepcopy
import hashlib
from pathlib import Path

import pymupdf
import pytest

from test_feature_binding_independent_round11 import local_pages, rewrite_case
from test_sourceclaim_freeze_independent_round10 import freeze_case, freeze, save
from judge_deviations import judge_one, load_corpus
from source_statements import statement_claim_candidates, statement_claim_receipt, replay_statement_claim


CASES = [
    ('通用滴定平台：具备动态滴定.等量滴定.手工滴定等功能。',
     '通用滴定平台：具备动态滴定。等量滴定。手工滴定等功能。'),
    ('输出滴定数据（excel或pdf等格式）.备份方法.打印报告。',
     '输出滴定数据（excel或pdf等格式）。备份方法。打印报告。'),
    ('双层叠加组合。', '双层叠加组合。'),
    ('强制对流方式。', '强制对流方式。'),
    ('发生器内置空气压缩机，能同时产生高纯氮气和空气',
     '发生器内置空气压缩机，能够同时产生高纯氮气和空气。'),
    ('具有USB.LAN通讯接口等，方便数据传输。', '具有USB、LAN通讯接口，方便数据传输。'),
]


def native_raw(source):
    return '设备型号：LOCAL-MODEL\n1、' + source + '\n2、工作方式：明确'


def parameter(requirement):
    return {'id':'fixture-field','device_seq':91,'device':'仪器','param_n':1,'star':False,'text':requirement}


@pytest.mark.parametrize('requirement,source', CASES)
def test_complete_statements_keep_words_values_and_local_raw_scopes(local_pages, requirement, source):
    page = local_pages.page(native_raw(source))
    candidates = statement_claim_candidates(requirement, page); assert len(candidates) == 1
    candidate = candidates[0]; proof = statement_claim_receipt(candidate)
    assert proof['source_span_basis'] == 'physical_source_page_text'
    assert page['text'][slice(*proof['source_span'])] == proof['raw_quote'] == '1、' + source
    for key in ['parent_context','following_boundary']:
        assert page['text'][slice(*proof[key]['span'])] == proof[key]['text']
    assert replay_statement_claim(requirement, [page], proof, candidate['text'])
    # This assertion targets the source-statement parser before the separate
    # display-only normalization adapter. Original words still stay in proof.
    result = judge_one(parameter(requirement), [page], [], allow_response_normalization=False)
    assert result['verdict'] == '无偏离'
    assert result['verified_source_claim'] == proof
    assert result['offered_text'] == candidate['text']
    assert result['offered_source_text'] == proof['raw_quote']
    if '能够' in source:
        assert '能够' in candidate['text']
    if '接口等' in requirement:
        assert candidate['text'] == source and '接口等' not in candidate['text']


@pytest.mark.parametrize('parent', ['可选配置：','本页仅供参考：','以下均不提供：',
                                   '本节不具备：','其他型号：','招标参数：','要求值：'])
def test_statement_parent_and_required_role_do_not_become_offered_commitments(local_pages, parent):
    req,source = CASES[4]
    raw = parent + '\n技术参数：\n' + native_raw(source)
    page = local_pages.page(raw)
    assert not statement_claim_candidates(req, page)
    assert judge_one(parameter(req), [page], [])['verdict'] not in {'无偏离','正偏离'}


@pytest.mark.parametrize('requirement,source', [
    ('发生器内置空气压缩机，能同时产生高纯氮气和空气','发生器外接空气压缩机，能够同时产生高纯氮气和空气。'),
    ('发生器内置空气压缩机，能同时产生高纯氮气和空气','发生器内置空气压缩机，能够产生高纯氮气。'),
    ('具有USB.LAN通讯接口等，方便数据传输。','具有USB通讯接口，方便数据传输。'),
    ('具有USB.LAN通讯接口等，方便数据传输。','具有USB-LAN转换器，方便数据传输。'),
    ('具有USB.LAN通讯接口等，方便数据传输。','具有USB、LAN输出文件格式，方便数据传输。'),
    ('具有USB.LAN通讯接口等，方便数据传输。','具有USB、LAN通讯接口（需另购），方便数据传输。'),
    ('强制对流方式。','强制对流方式，仅用于另一型号。'),
])
def test_wrong_objects_members_and_conditions_are_not_statement_equivalence(local_pages, requirement, source):
    page = local_pages.page(native_raw(source))
    assert not statement_claim_candidates(requirement, page)
    assert judge_one(parameter(requirement), [page], [])['verdict'] not in {'无偏离','正偏离'}


def test_list_separators_cannot_be_erased_or_used_to_change_decimals_latin_model_or_units(local_pages):
    pairs = [
        ('具有动态滴定.等量滴定.手工滴定功能。','具有动态滴定等量滴定手工滴定功能。'),
        ('测量精度0.001mV.自动控制.存储数据。','测量精度0。001mV。自动控制。存储数据。'),
        ('采用A.B型号.自动控制.存储数据。','采用A。B型号。自动控制。存储数据。'),
        ('力值50N.自动控制.存储数据。','力值50mN。自动控制。存储数据。'),
    ]
    for req,source in pairs:
        assert not statement_claim_candidates(req, local_pages.page(native_raw(source)))


def test_native_tiny_portable_or_quantity_statement_cannot_bypass_the_other_typed_routes(local_pages):
    for req in ['便携','1台']:
        page = local_pages.page(native_raw(req))
        assert not statement_claim_candidates(req, page)
        if req == '便携':
            assert judge_one(parameter(req), [page], [])['verdict'] not in {'无偏离','正偏离'}


def test_source_statement_needs_opaque_local_page_and_unmodified_identity(local_pages):
    req, source = CASES[0];raw = native_raw(source)
    assert not statement_claim_candidates(req, local_pages.page(raw, trusted=False, approved=True))
    page = local_pages.page(raw);candidate = statement_claim_candidates(req,page)[0]
    proof = statement_claim_receipt(candidate)
    for change in [{'page':True},{'device_seq':92},{'kind':'brochure'},{'source_column':'required'},
        {'_local_source_page_receipt':str(page['_local_source_page_receipt'])},{'text':raw+'\n仅供参考'}]:
        changed = dict(page,**change)
        assert not statement_claim_candidates(req,changed)
        assert not replay_statement_claim(req,[changed],proof,candidate['text'])
    assert statement_claim_receipt(dict(candidate,text='外来回答')) is None
    assert statement_claim_receipt(dict(candidate,_verified_source_statement_receipt=str(candidate['_verified_source_statement_receipt']))) is None
    path=Path(page['source_path']);path.write_bytes(path.read_bytes()+b'\nchanged original')
    assert not statement_claim_candidates(req,page)


@pytest.mark.parametrize('requirement,source', [CASES[0],CASES[4],CASES[5]])
def test_real_freeze_replays_new_statement_rules(freeze_case,requirement,source):
    rewrite_case(freeze_case,requirement,native_raw(source))
    row=deepcopy(freeze_case['judgement']);row['source_claim_replay']={'approved':True}
    effective=freeze(freeze_case,row)['clauses'][0]['effective']
    proof=effective['verified_source_claim']
    if '能够' in source:
        assert proof['protocol']=='supported_response_normalization_v1'
        assert proof['rule']=='closed_ability_modal_typography'
        assert proof['semantic_approval'] is False
        assert effective['offered_text']==requirement
        base=proof['base_source_claim']
        assert base['protocol']=='source_statement_v1'
        assert base['rule']=='closed_ability_modal_same_object_predicate'
        assert base['claimed_body']==proof['source_body_before_normalization']==source
        assert base['raw_quote']==proof['raw_quote']=='1、'+source
        pages=load_corpus(freeze_case['work']/'att_corpus')[91]
        candidates=[c for p in pages for c in statement_claim_candidates(requirement,p)]
        assert len(candidates)==1 and statement_claim_receipt(candidates[0])==base
        assert replay_statement_claim(requirement,pages,base,source)
        assert any(e.get('verified_source_claim')==base for e in effective['evidence'])
    else:
        assert proof['protocol']=='source_statement_v1'
    assert effective['source_claim_replay']['protocol']=='local_source_claim_replay_v1'
    assert effective['offered_source_text']=='1、'+source


@pytest.mark.parametrize('change',['body','enum_positions','parent','next','basis','page','kind'])
def test_statement_freeze_rejects_forged_parts_even_if_all_mounts_agree(freeze_case,change):
    req,source=CASES[0];rewrite_case(freeze_case,req,native_raw(source))
    row=deepcopy(freeze_case['judgement']);proof=deepcopy(row['verified_source_claim'])
    if change=='body':proof['claimed_body']='外来回答'
    elif change=='enum_positions':proof['typed_equivalence']['aligned_separator_positions']=[0,1]
    elif change=='parent':proof['parent_context']['text']='招标参数：'
    elif change=='next':proof['following_boundary']['text']='仅在特定条件下'
    elif change=='basis':proof['source_span_basis']='verified_offered_column_text'
    elif change=='page':proof['page']=2
    elif change=='kind':proof['kind']='brochure'
    row['verified_source_claim']=deepcopy(proof)
    for item in row['evidence']+row['offered_components']:
        if item.get('verified_source_claim'):item['verified_source_claim']=deepcopy(proof)
    row['source_claim_replay']={'approved':True}
    with pytest.raises(ValueError):freeze(freeze_case,row)


def write_column_case(package, corpus_directory):
    path=package/'独立技术偏离表.pdf'
    with pymupdf.open()as pdf:
        page=pdf.new_page(width=600,height=800)
        page.insert_text((305,70),'投标设备（技术）参数',fontname='china-s',fontsize=10)
        page.insert_text((30,120),'不便携',fontname='china-s',fontsize=10)
        page.insert_text((305,120),'便携',fontname='china-s',fontsize=10)
        pdf.save(path)
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    raw='招标要求：不便携\n投标值：便携'
    projection={'text':'便携','text_sha256':hashlib.sha256('便携'.encode()).hexdigest(),
        'source_sha256':digest,'page':1,'body_bbox':[300,101,500,550],
        'header_bbox':[300,40,500,100],'header_text':'投标设备（技术）参数',
        'verification_status':'auto_passed','needs_review':False}
    save(corpus_directory/'eq91_confirm.json',{'seq':91,'file':path.name,'path':str(path),
        'source_file':path.name,'source_sha256':digest,'kind':'confirm','page_texts':[{
            'page':1,'width':600,'height':800,'text':raw,'source':'recognition_import',
            'source_sha256':digest,'verification_status':'auto_passed','needs_review':False,
            'verified_offered_projection':projection}]})
    pages=load_corpus(corpus_directory)[91]
    selected=next(page for page in pages if page.get('_verified_offered_column_receipt'))
    return path,pages,selected


def test_portable_requires_real_offered_column_receipt_and_retains_physical_projection(tmp_path):
    package=tmp_path/'package';package.mkdir();corpus=tmp_path/'corpus';corpus.mkdir()
    path,pages,selected=write_column_case(package,corpus)
    candidate=statement_claim_candidates('便携',selected)[0];proof=statement_claim_receipt(candidate)
    assert proof['source_span_basis']=='verified_offered_column_text'
    assert proof['raw_quote']=='便携' and proof['source_span']==[0,2]
    assert proof['verified_offered_projection']==selected['_verified_offered_column_receipt'].metadata()
    assert proof['physical_page_text_sha256']==proof['verified_offered_projection']['verified_page_text_sha256']
    assert replay_statement_claim('便携',pages,proof,'便携')
    assert judge_one(parameter('便携'),pages,[])['verdict']=='无偏离'
    for change in [{'text':'不便携'},{'_verified_offered_column_receipt':str(selected['_verified_offered_column_receipt'])},
                   {'source_column':'required'},{'offered_column':False}]:
        assert not statement_claim_candidates('便携',dict(selected,**change))


def prepare_column_freeze(case):
    path,pages,selected=write_column_case(Path(case['paths']['package_root']),case['work']/'att_corpus')
    official=path.with_name('official.pdf');official.write_bytes(path.read_bytes())
    p=parameter('便携');p.update(device='测试设备',n=1,index=1,needs_review=False,
        sources=[{'file':'official.pdf','page':1,'source_sha256':hashlib.sha256(official.read_bytes()).hexdigest()}])
    save(case['work']/'requirements.json',{'devices':[{'seq':91,'name':'测试设备'}],
        'tech_params':[p],'star_clauses':[],'counts':{'tech_params':1}})
    save(case['work']/'devices.json',[{'seq':91,'name':'测试设备','params':[p]}])
    row=judge_one(p,pages,[]);assert row['verdict']=='无偏离'
    case['judgement']=row;save(case['work']/'deviation_judgements.json',{'judgements':[row]})
    return row


def test_real_freeze_portable_uses_right_column_and_source_basis(freeze_case):
    prepare_column_freeze(freeze_case)
    effective=freeze(freeze_case)['clauses'][0]['effective']
    proof=effective['verified_source_claim']
    assert effective['offered_text']=='便携' and effective['offered_source_text']=='便携'
    assert proof['source_span_basis']=='verified_offered_column_text'
    assert any(e['verified_offered_projection']==proof['verified_offered_projection']for e in effective['evidence'])


@pytest.mark.parametrize('change',['column_bbox','physical_page_sha','native_basis'])
def test_freeze_cannot_relabel_or_rebind_a_verified_column_statement(freeze_case,change):
    row=deepcopy(prepare_column_freeze(freeze_case));proof=deepcopy(row['verified_source_claim'])
    if change=='column_bbox':proof['verified_offered_projection']['body_bbox'][0]=30
    elif change=='physical_page_sha':proof['physical_page_text_sha256']='0'*64
    else:proof['source_span_basis']='physical_source_page_text'
    row['verified_source_claim']=deepcopy(proof)
    for item in row['evidence']+row['offered_components']:
        if item.get('verified_source_claim'):
            item['verified_source_claim']=deepcopy(proof)
            if change=='column_bbox':item['verified_offered_projection']=deepcopy(proof['verified_offered_projection'])
    with pytest.raises(ValueError):freeze(freeze_case,row)

"""Round 3: stricter locations, lossless paragraph segmentation, no score easing."""
from __future__ import annotations
from pathlib import Path
from copy import deepcopy
import hashlib
import json
import sys

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import score_against_v8 as scoring


def make_document(path,image,body):
    doc=Document();doc.add_paragraph('项目名称：独立评分回归项目')
    doc.add_heading('1、技术参数',1)
    table=doc.add_table(rows=2,cols=12)
    headers=['序号','货物名称','型号','品牌','招标文件要求参数','投标设备参数','偏离情况','单位','数量','单价','合价','证明材料页码']
    for cell,value in zip(table.rows[0].cells,headers):cell.text=value
    for cell,value in zip(table.rows[1].cells,['1','设备甲','A1','甲牌','1 容量≥100mL','1 容量120mL','正偏离','台','1','____','____','第1页']):cell.text=value
    doc.add_picture(str(image));doc.add_paragraph('图1 来源原件','Caption')
    for kind,value in body:
        if isinstance(kind,int):doc.add_heading(value,kind)
        else:doc.add_paragraph(value)
    doc.save(path)


@pytest.fixture
def compare_case(tmp_path):
    image=tmp_path/'image.png';Image.new('RGB',(80,50),'red').save(image)
    def run(reference_rows,actual_rows):
        reference=tmp_path/'reference.docx';actual=tmp_path/'actual.docx'
        make_document(reference,image,reference_rows);make_document(actual,image,actual_rows)
        original=reference.read_bytes()
        before=scoring.score(reference,reference);result=scoring.score(actual,reference)
        assert reference.read_bytes()==original
        assert before['score']==100 and before['blocked_99'] is False
        assert {c['id']:c['max_points'] for c in before['categories']}=={c['id']:c['max_points'] for c in result['categories']}
        assert len([i for i in before['items'] if i['group']=='business'])==len([i for i in result['items'] if i['group']=='business'])
        return result
    return run


def business(report,text):
    return [i for i in report['items'] if i['group']=='business' and i.get('expected')==text]


def test_same_leaf_heading_in_different_parent_cannot_match_by_full_text_presence(compare_case):
    reference=[(1,'2、甲章节'),(2,'共同声明'),('p','仅在甲章节承诺甲。'),(1,'3、乙章节'),(2,'共同声明'),('p','仅在乙章节承诺乙。')]
    actual=[(1,'2、甲章节'),(2,'共同声明'),('p','仅在乙章节承诺乙。'),(1,'3、乙章节'),(2,'共同声明'),('p','仅在甲章节承诺甲。')]
    result=compare_case(reference,actual)
    assert business(result,'仅在甲章节承诺甲。')[0]['status']=='pending'
    assert business(result,'仅在乙章节承诺乙。')[0]['status']=='pending'
    assert business(result,'仅在甲章节承诺甲。')[0]['candidate_scope_only'] is True


def test_repeated_heading_occurrence_is_part_of_identity(compare_case):
    reference=[(1,'2、承诺'),(2,'声明'),('p','首份声明。'),(2,'声明'),('p','第二份声明。')]
    actual=[(1,'2、承诺'),(2,'声明'),('p','第二份声明。'),(2,'声明'),('p','首份声明。')]
    result=compare_case(reference,actual)
    assert business(result,'首份声明。')[0]['status']=='pending'
    assert business(result,'第二份声明。')[0]['status']=='pending'
    assert business(result,'第二份声明。')[0]['reference_heading_path'][-1]['occurrence']==2


def test_within_section_matching_is_monotonic_not_an_unordered_pool(compare_case):
    result=compare_case([(1,'2、承诺'),('p','承诺第一事项。'),('p','承诺第二事项。')],
                        [(1,'2、承诺'),('p','承诺第二事项。'),('p','承诺第一事项。')])
    units=business(result,'承诺第一事项。')+business(result,'承诺第二事项。')
    assert sum(i['status']=='match' for i in units)==1
    assert sum(i['status']=='pending' for i in units)==1


def test_one_reference_paragraph_can_match_lossless_consecutive_actual_paragraphs(compare_case):
    text='2小时响应；48小时到场。'
    result=compare_case([(1,'2、服务'),('p',text)],[(1,'2、服务'),('p','2小时响应；'),('p','48小时到场。')])
    item=business(result,text)[0]
    assert item['status']=='match' and item['alignment_kind']=='1:2'
    assert len(item['actual_locations'])==2
    assert ''.join(s['normalized_text'] for s in item['actual_spans'])==scoring._norm(text)


def test_multiple_reference_paragraphs_can_match_one_actual_with_disjoint_normalized_spans(compare_case):
    result=compare_case([(1,'2、服务'),('p','2小时响应；'),('p','48小时到场。')],
                        [(1,'2、服务'),('p','2小时响应；\n 48小时到场。')])
    first=business(result,'2小时响应；')[0];second=business(result,'48小时到场。')[0]
    assert first['status']==second['status']=='match'
    assert first['actual_locations']==second['actual_locations']
    assert first['actual_spans'][0]['normalized_span'][1]==second['actual_spans'][0]['normalized_span'][0]
    assert scoring._norm(second['actual_spans'][0]['raw_cover_text'])==scoring._norm('48小时到场。')


@pytest.mark.parametrize('altered',['72小时到场。','48天到场。','48小时不到场。'])
def test_split_alignment_never_discards_changed_number_unit_or_word(compare_case,altered):
    text='2小时响应；48小时到场。'
    result=compare_case([(1,'2、服务'),('p',text)],[(1,'2、服务'),('p','2小时响应；'),('p',altered)])
    item=business(result,text)[0]
    assert item['status']=='pending' and item['earned_points']==0
    assert item['candidate_locations'] and item['actual']
    assert item['actual_spans']==[]


def test_one_to_many_cannot_skip_intervening_new_contract_condition(compare_case):
    text='2小时响应；48小时到场。'
    result=compare_case([(1,'2、服务'),('p',text)],[(1,'2、服务'),('p','2小时响应；'),('p','仅在另付费用后生效。'),('p','48小时到场。')])
    assert business(result,text)[0]['status']=='pending'


def test_duplicate_reference_occurrence_cannot_reuse_one_actual_paragraph(compare_case):
    result=compare_case([(1,'2、服务'),('p','重复承诺。'),('p','重复承诺。')],[(1,'2、服务'),('p','重复承诺。')])
    assert sum(i['status']=='match' for i in business(result,'重复承诺。'))==1


def test_diagnostic_spans_handle_composition_without_changing_matching_text(compare_case):
    result=compare_case([(1,'2、服务'),('p','é'),('p','ff第二承诺。')],[(1,'2、服务'),('p','e\u0301 ff第二承诺。')])
    first=business(result,'é')[0];second=business(result,'ff第二承诺。')[0]
    assert first['status']==second['status']=='match'
    assert first['actual_spans'][0]['raw_cover_text']=='e\u0301'
    assert first['actual_spans'][0]['normalized_text']=='é'
    assert second['actual_spans'][0]['normalized_text']=='ff第二承诺。'


@pytest.fixture
def image_case(tmp_path):
    from reference_image_equivalence import inspect_docx_images
    package=tmp_path/'package';package.mkdir();work=tmp_path/'work';work.mkdir();(tmp_path/'config').mkdir()
    (tmp_path/'config/paths.json').write_text(json.dumps({'package_root':str(package)}))
    source=package/'source.png';image=Image.new('RGB',(100,80))
    image.putdata([((x*17)%256,(y*19)%256,((x+y)*23)%256) for y in range(80) for x in range(100)]);image.save(source)
    rt={'backend':'native_image','resize':{'width':100,'height':80,'resample':'lanczos'},'encode':{'format':'JPEG','quality':92,'subsampling':2,'optimize':True,'progressive':False}}
    ct=deepcopy(rt);ct['resize'].update(width=80,height=64);ct['encode']['quality']=62
    ref_image=tmp_path/'reference.jpg';cand_image=tmp_path/'candidate.jpg'
    image.save(ref_image,'JPEG',quality=92,subsampling=2,optimize=True,progressive=False)
    image.resize((80,64),Image.LANCZOS).save(cand_image,'JPEG',quality=62,subsampling=2,optimize=True,progressive=False)
    reference=tmp_path/'reference.docx';candidate=tmp_path/'candidate.docx';body=[(1,'2、商务'),('p','同一完整承诺。')]
    make_document(reference,ref_image,body);make_document(candidate,cand_image,body)
    proof={'reference_index':0,'reference_asset_sha256':inspect_docx_images(reference)[0]['asset_sha256'],
        'candidate_index':0,'candidate_asset_sha256':inspect_docx_images(candidate)[0]['asset_sha256'],
        'source_file':'source.png','source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'source_page':1,'source_region':None,
        'reference_transform':rt,'candidate_transform':ct}
    def manifest(proofs):
        data={'schema_version':'1.0.0','reference_docx_sha256':hashlib.sha256(reference.read_bytes()).hexdigest(),
            'candidate_docx_sha256':hashlib.sha256(candidate.read_bytes()).hexdigest(),'proofs':proofs}
        (work/'reference_image_equivalence.proofs.json').write_text(json.dumps(data));return data
    return {'root':tmp_path,'work':work,'source':source,'reference':reference,'candidate':candidate,
        'reference_image':ref_image,'candidate_image':cand_image,'proof':proof,'manifest':manifest,'body':body}


def image_points(report):return sum(i['earned_points'] for i in report['items'] if i['group']=='image')


def test_image_points_require_live_dual_replay_not_saved_match_flags(image_case):
    c=image_case;c['manifest']([])
    (c['work']/'reference_image_equivalence.report.json').write_text(json.dumps({'verified_equivalences':136,'images':[{'status':'match'}]}))
    pending=scoring.score(c['candidate'],c['reference'],work_dir=c['work'])
    assert image_points(pending)==0
    c['manifest']([c['proof']]);verified=scoring.score(c['candidate'],c['reference'],work_dir=c['work'])
    assert image_points(verified)==12
    image=next(i for i in verified['items'] if i['group']=='image')
    assert image['verification_basis']=='exact_common_source_dual_replay'
    assert image['expected']!=image['actual'],'cross-side pixels differ; both replay their own actual pixels'
    assert image['common_source_dual_replay_proof']['replay']['candidate']['replayed_pixel_sha256']==image['actual']


def test_source_change_or_stale_nonempty_proof_never_reuses_previous_match(image_case):
    c=image_case;data=c['manifest']([c['proof']])
    data['candidate_docx_sha256']='0'*64;(c['work']/'reference_image_equivalence.proofs.json').write_text(json.dumps(data))
    stale=scoring.score(c['candidate'],c['reference'],work_dir=c['work'])
    assert image_points(stale)==0
    assert any(b['code']=='image_equivalence_check_error' for b in stale['blockers_99'])
    c['manifest']([c['proof']]);Image.new('RGB',(100,80),'blue').save(c['source'])
    changed=scoring.score(c['candidate'],c['reference'],work_dir=c['work'])
    assert image_points(changed)==0


@pytest.mark.parametrize('display',['crop','inherited_hidden'])
def test_exact_pixel_path_cannot_bypass_actual_docx_visible_boundary(image_case,display):
    c=image_case;make_document(c['candidate'],c['reference_image'],c['body'])
    doc=Document(c['candidate'])
    if display=='crop':
        fill=next(doc.element.body.iter(qn('pic:blipFill')));crop=OxmlElement('a:srcRect');crop.set('l','30000');fill.append(crop)
    else:
        hidden=doc.styles.add_style('HiddenEvidence',WD_STYLE_TYPE.CHARACTER);hidden.font.hidden=True
        next(r for p in doc.paragraphs for r in p.runs if r._r.findall('.//'+qn('w:drawing'))).style=hidden
    doc.save(c['candidate'])
    result=scoring.score(c['candidate'],c['reference'],work_dir=c['work'])
    assert image_points(result)==0


def test_verified_one_candidate_occurrence_cannot_fill_two_reference_occurrences(image_case):
    c=image_case;doc=Document(c['reference']);doc.add_picture(str(c['reference_image']));doc.add_paragraph('图2 第二次引用','Caption');doc.save(c['reference'])
    c['manifest']([c['proof']])
    result=scoring.score(c['candidate'],c['reference'],work_dir=c['work'])
    assert image_points(result)==6
    assert sum(i['group']=='image' for i in result['items'])==2
    assert sum(i['group']=='image' and i['status']=='pending' for i in result['items'])==1


def test_direct_and_replay_edges_are_allocated_once_with_maximum_valid_coverage(image_case):
    c=image_case;doc=Document(c['reference']);doc.add_picture(str(c['candidate_image']));doc.add_paragraph('图2 第二次引用','Caption');doc.save(c['reference'])
    doc=Document(c['candidate']);doc.add_picture(str(c['candidate_image']));doc.add_paragraph('图2 第二次引用','Caption');doc.save(c['candidate'])
    c['manifest']([c['proof']]);result=scoring.score(c['candidate'],c['reference'],work_dir=c['work'])
    assert image_points(result)==12
    allocated=[i['actual_image_index'] for i in result['items'] if i['group']=='image' and i['status']=='match']
    assert len(allocated)==len(set(allocated))==2

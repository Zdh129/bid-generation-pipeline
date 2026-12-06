"""Independent four-object literal material and native source authority guards."""
from pathlib import Path
from copy import deepcopy
import importlib.util,sys,pytest
R=Path(__file__).resolve().parents[1];B=R.parent;S=R/'tools'
sys.path[:0]=[str(R/'tools'),str(R/'tests')]
from test_feature_binding_independent_round11 import local_pages
spec=importlib.util.spec_from_file_location('C_native_materials',S/'structural_materials.py');h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
REQ='材质：镜面不锈钢工作室，外壳：冷轧钢板，表面静电喷涂；保温层：优质岩棉板（带CE认证）；加热器：不锈钢电热管'
FIELDS='构成：工作室：镜面不锈钢工作室\n外壳：冷轧钢板，表面静电喷涂\n保温层：优质岩棉板（带CE认证）\n加热器：不锈钢电热管'
def raw(fields=FIELDS,parent='',footer=''):
 return parent+'\n型号：MATERIAL-A\n技术参数：\n'+fields+'\n额定功率：3.0kw\n可增加配置：隔板、RS485接口\n'+footer


def test_all_four_material_objects_have_separate_native_source_and_no_global_CE_inference(local_pages):
 page=local_pages.page(raw(),kind='other');c=h.structural_material_candidates(REQ,page)[0];p=h.structural_material_receipt(c)
 assert c['text']==REQ and p['raw_quote']==FIELDS
 assert [x['object']for x in p['object_material_AND_graph']]==['工作室','外壳','保温层','加热器']
 for x in p['object_material_AND_graph']:
  s=x['value_source_part'];assert page['text'][slice(*s['span'])]==s['raw_text']==x['source_value_raw']
 assert 'CE'in p['object_material_AND_graph'][2]['source_value_raw']
 assert all('CE'not in x['source_value_raw']for x in p['object_material_AND_graph']if x['object']!='保温层')
 assert p['CE_scope_only_the_explicit_insulation_source_statement']is True
 assert p['no_certificate_registry_or_current_validity_claim']is True
 assert len(p['native_source_binding']['four_object_lines_and_independent_next_field'])==5
 assert h.replay_structural_materials(REQ,[page],p,REQ)

@pytest.mark.parametrize('changed',[FIELDS.replace('构成：工作室：镜面不锈钢工作室\n',''),
 FIELDS.replace('（带CE认证）','')+'\n外箱认证：CE认证',
 FIELDS.replace('加热器：不锈钢电热管','加热器：冷轧钢板'),
 FIELDS.replace('外壳：冷轧钢板，表面静电喷涂','外壳：不锈钢电热管'),
 FIELDS.replace('优质岩棉板','普通岩棉板'),FIELDS.replace('工作室：','选配工作室：')])
def test_missing_object_or_material_and_certificate_cannot_be_borrowed_between_parts(local_pages,changed):
 assert not h.structural_material_candidates(REQ,local_pages.page(raw(changed),kind='other'))

@pytest.mark.parametrize('deny',['本机不支持加热器','本机无法提供保温层','本机未包含外壳','本机不配置工作室'])
def test_unambiguous_object_negative_after_positive_fields_cannot_be_ignored(local_pages,deny):
 assert not h.structural_material_candidates(REQ,local_pages.page(raw(footer=deny),kind='other'))


def test_unrelated_fan_exception_stays_raw_without_becoming_a_material_or_supply_assertion(local_pages):
 page=local_pages.page(raw(footer='附加功能：4档3速调速风机（230型无风机调速）'),kind='other');p=h.structural_material_receipt(h.structural_material_candidates(REQ,page)[0])
 assert '230型无风机调速'in p['complete_following_source_preserved']['text']
 assert '230型无风机调速'not in p['claimed_body']
 assert p['no_scope_or_fan_or_optional_text_masked']is True

@pytest.mark.parametrize('prefix',['以下均为选配：','本页参数均为样例：','测试条件：样机专用','招标参数：'])
def test_parent_qualification_not_cleared_by_model_or_technical_child(local_pages,prefix):
 assert not h.structural_material_candidates(REQ,local_pages.page(raw(parent=prefix),kind='other'))


def test_json_coordinates_are_not_a_native_page_and_canonical_type_forgery_fails(local_pages):
 page=local_pages.page(raw(),kind='other');c=h.structural_material_candidates(REQ,page)[0];p=h.structural_material_receipt(c)
 for alter in [dict(page,source_column=False),dict(page,page=True),dict(page,kind='brochure'),dict(page,_local_source_page_receipt=str(page['_local_source_page_receipt']))]:
  assert not h.structural_material_candidates(REQ,alter)
 assert h.structural_material_receipt({**c,h._KEY:str(c[h._KEY])})is None
 for field,value in [('native_source_binding',{'approved':True}),('source_span',[False,True]),('no_material_or_CE_scope_inference',1)]:
  forged=deepcopy(p);forged[field]=value;assert not h.replay_structural_materials(REQ,[page],forged,REQ)
 forged=deepcopy(p);forged['object_material_AND_graph'][2]['object']='外壳'
 assert not h.replay_structural_materials(REQ,[page],forged,REQ)

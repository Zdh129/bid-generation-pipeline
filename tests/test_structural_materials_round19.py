from copy import deepcopy
from pathlib import Path
import importlib.util
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]; BASE = ROOT.parent; STAGE = ROOT / 'tools'
sys.path[:0] = [str(STAGE), str(ROOT / 'tests'), str(ROOT / 'tools')]
from test_feature_binding_independent_round11 import local_pages
from test_named_properties_independent_round13 import pages
spec = importlib.util.spec_from_file_location('R19_material_AND', STAGE / 'structural_materials.py')
h = importlib.util.module_from_spec(spec); spec.loader.exec_module(h)

REQ = '材质：镜面不锈钢工作室，外壳：冷轧钢板，表面静电喷涂；保温层：优质岩棉板（带CE认证）；加热器：不锈钢电热管'
FIELDS = '构成：工作室：镜面不锈钢工作室\n外壳：冷轧钢板，表面静电喷涂\n保温层：优质岩棉板（带CE认证）\n加热器：不锈钢电热管'


def raw(fields=FIELDS, parent='', after='额定功率：3.0kw', tail=''):
    return parent + '\n型号：MODEL-A\n技术参数：\n' + fields + '\n' + after + '\n附属品：隔板：2件\n可增加配置：隔板、RS485接口\n' + tail


def test_all_four_objects_material_values_and_CE_scope_replay_from_native_original_lines(local_pages):
    page = local_pages.page(raw(), kind='other'); c = h.structural_material_candidates(REQ, page)[0]; p = h.structural_material_receipt(c)
    assert c['text'] == REQ and p['raw_quote'] == FIELDS
    assert len(p['object_material_AND_graph']) == 4
    assert p['CE_scope_only_the_explicit_insulation_source_statement'] is True
    assert p['no_certificate_registry_or_current_validity_claim'] is True
    assert '可增加配置' in p['complete_following_source_preserved']['text']
    assert p['no_scope_or_fan_or_optional_text_masked'] is True
    assert h.replay_structural_materials(REQ, [page], p, REQ)
    for item in p['object_material_AND_graph']:
        part = item['value_source_part']; assert page['text'][slice(*part['span'])] == part['raw_text']
    assert len(p['native_source_binding']['four_object_lines_and_independent_next_field']) == 5


@pytest.mark.parametrize('fields', [
    FIELDS.replace('构成：工作室：镜面不锈钢工作室\n', ''), FIELDS.replace('镜面不锈钢工作室', '普通不锈钢工作室'),
    FIELDS.replace('（带CE认证）', ''), FIELDS.replace('带CE认证', '带CE选件'),
    FIELDS.replace('外壳：冷轧钢板，表面静电喷涂', '外壳：不锈钢电热管'),
    FIELDS.replace('加热器：不锈钢电热管', '加热器：冷轧钢板，表面静电喷涂'),
    FIELDS.replace('保温层：优质岩棉板（带CE认证）', '保温层：优质岩棉板\n电源：带CE认证'),
    FIELDS + '（仅用于设备A）', FIELDS.replace('外壳：', '选配外壳：'),
])
def test_no_missing_object_wrong_material_certificate_borrowing_or_condition_removal(local_pages, fields):
    assert not h.structural_material_candidates(REQ, local_pages.page(raw(fields), kind='other'))


@pytest.mark.parametrize('parent', ['以下均为选配：', '本页不提供：', '典型数据：', '以下参数均为示例：',
                                    '样品条件：粉末A', '招标参数：'])
def test_parent_scope_is_not_reset_by_model_or_technical_heading(local_pages, parent):
    assert not h.structural_material_candidates(REQ, local_pages.page(raw(parent=parent), kind='other'))


@pytest.mark.parametrize('after', ['测试条件：上述仅作功能演示', '测量条件：演示值', '供货范围：未供货', '额定功率：3.0kw（仅供演示）'])
def test_closing_condition_is_not_discarded_as_an_independent_field(local_pages, after):
    assert not h.structural_material_candidates(REQ, local_pages.page(raw(after=after), kind='other'))


@pytest.mark.parametrize('footer', ['以上参数仅供参考。', '本页参数均为示例。', '以上全部为选配。'])
def test_document_scope_is_checked_even_if_optional_peers_are_empty(local_pages, footer):
    page = local_pages.page(raw(tail=footer), kind='other')
    assert not h.structural_material_candidates(REQ, page, all_pages=[])


def test_genuine_PDF_native_text_is_required_not_just_provider_review_or_bbox_flags(local_pages):
    # An attested OCR string different from the actual native PDF cannot bind
    # native labels/values, even when a provider supplies plausible metadata.
    page = local_pages.page(raw(), kind='other'); path = Path(page['source_path'])
    for altered in [dict(page, _local_source_page_receipt=str(page['_local_source_page_receipt'])),
                    dict(page, source_column='offered'), dict(page, offered_column=True), dict(page, page=True),
                    dict(page, text=page['text'].replace('镜面不锈钢', '钛金属'))]:
        assert not h.structural_material_candidates(REQ, altered)
    c = h.structural_material_candidates(REQ, page)[0]; p = h.structural_material_receipt(c)
    assert h.structural_material_receipt(dict(c, _verified_structural_materials_receipt=str(c['_verified_structural_materials_receipt']))) is None
    for field in ['native_source_binding', 'object_material_AND_graph', 'following_boundary', 'source_model_context']:
        q = deepcopy(p); q[field] = {'forged': True}; assert not h.replay_structural_materials(REQ, [page], q, REQ)
    q = deepcopy(p); q['no_scope_or_fan_or_optional_text_masked'] = 1
    assert not h.replay_structural_materials(REQ, [page], q, REQ)
    q = deepcopy(p); q['source_span'][0] = False
    assert not h.replay_structural_materials(REQ, [page], q, REQ)
    assert not h.replay_structural_materials(REQ, [page, page], p, REQ)
    path.write_bytes(path.read_bytes() + b'\nnew bytes')
    assert h.structural_material_receipt(c) is None


def test_material_object_denial_is_reconciled_without_masking_a_fan_exception(local_pages):
    page = local_pages.page(raw(tail='本机不提供保温层'), kind='other')
    assert not h.structural_material_candidates(REQ, page)
    # This retained exception concerns fan-speed adjustment, not any material
    # object; neither the source line nor the word 无 is masked.
    page = local_pages.page(raw(tail='附加功能：4档3速调速风机（230型无风机调速）'), kind='other')
    c = h.structural_material_candidates(REQ, page)[0]; p = h.structural_material_receipt(c)
    assert '230型无风机调速' in p['complete_following_source_preserved']['text']
    assert p['no_scope_or_fan_or_optional_text_masked'] is True


@pytest.mark.parametrize('footer', ['本机不支持加热器', '本机无法提供保温层', '本机未包含外壳', '本机不配置工作室'])
def test_all_explicit_negative_predicates_of_the_four_material_objects_are_reconciled(local_pages, footer):
    assert not h.structural_material_candidates(REQ, local_pages.page(raw(tail=footer), kind='other'))

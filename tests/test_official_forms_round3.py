import hashlib
from pathlib import Path
import sys

import pytest
from docx import Document
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from project_sections import letter,warranty
from form_content import form_paragraphs
from entity_sections import signature_paragraphs


def project():
    return {'project_name':'乙项目','project_code':'B-7','package_no':'7','addressee':'乙采购人','bidder_name':'乙供应商',
        'delivery':'通知后75日内交付','delivery_location':'乙地','warranty':'验收后3年','package_ceiling':123456,
        'letter_style':'official_form','business_content_confirmed':True,
        'commercial_items':[[key,'本项目约定','无偏离'] for key in ['质量标准','投标有效期','投标保证金','付款方式','履约保证金']],
        'entity_profile':{'representative_mode':'legal','legal_representative':{'name':'乙代表'}},'signature_placeholder':'____________'}


def test_official_letter_has_all_clauses_and_explicit_project_fields():
    p=project();rows=letter(p,'2026年12月1日');text='\n'.join(rows)
    assert len(rows)==14
    assert all(any(row.startswith(str(i)+'.') for row in rows) for i in range(1,13))
    assert '乙代表（法定代表人）' in text and '包7' in text and '通知后75日内交付' in text
    assert '验收后3年' in text and '123456' not in text and '____________________' in text
    assert '60日历日' not in text and '2年' not in text
    assert '____________' in signature_paragraphs(p,'2026-12-01')[1]


def test_unknown_signer_and_unconfirmed_commitments_stay_pending():
    p=project();p['entity_profile']={};p['business_content_confirmed']=False
    text='\n'.join(letter(p,'2026-12-01'))
    assert '签字代表【待确认】' in text
    assert '投标保证金：【待确认】' in text
    assert '完全响应招标文件要求' not in text


def test_template_paragraph_binding_rejects_changed_source_and_bad_index(tmp_path):
    source=tmp_path/'form.docx';d=Document();d.add_paragraph('注： 品牌应唯一。');d.save(source)
    p={'form_template':{'path':str(source),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'sections':{'quote_notes':[0]}}}
    assert form_paragraphs(p,'quote_notes')==['注：品牌应唯一。']
    p['form_template']['sections']['quote_notes']=[True]
    with pytest.raises(ValueError):form_paragraphs(p,'quote_notes')
    p['form_template']['sections']['quote_notes']=[0]
    source.write_bytes(b'changed original')
    with pytest.raises(ValueError,match='SHA'):form_paragraphs(p,'quote_notes')


def test_warranty_uses_current_project_period_and_confirmation():
    p=project();p['warranty_commitment_paragraphs']=['承担{warranty}的服务责任。']
    assert warranty(p)==['承担验收后3年的服务责任。']
    p['business_content_confirmed']=False
    assert '待确认' in warranty(p)[0]


def test_explicit_reference_pagination_uses_visible_cover_and_decimal_default(monkeypatch):
    import bid_r3_fixes as pagination
    from docx.oxml.ns import qn
    p={'layout':{'pagination':'continuous','hide_cover_page_number':False,
        'implicit_decimal_numbering':True,'footer_prefix':'第 ','footer_suffix':' 页'}}
    monkeypatch.setattr(pagination,'load_project',lambda root:p)
    doc=Document();doc.add_section()
    pagination.apply_page_numbering(doc,lambda run,**kwargs:None)
    first,second=doc.sections
    assert not first.different_first_page_header_footer and not second.different_first_page_header_footer
    assert dict(first._sectPr.find(qn('w:pgNumType')).attrib)=={qn('w:start'):'1'}
    assert second._sectPr.find(qn('w:pgNumType')) is None
    assert first.footer.paragraphs[0].text.startswith('第 ') and first.footer.paragraphs[0].text.endswith(' 页')

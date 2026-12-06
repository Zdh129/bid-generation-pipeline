"""项目事实隔离、人工复核边界和外部识别模式的回归测试。"""
import ast
import copy
import hashlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import project_sections as sections
import bid_r9b_fixes as reviews
import bid_r10_fixes as overlay
import bid_r4_fixes as row_audit


class ProjectRenderingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.proof = Path(self.tmp.name) / "proof.pdf"
        self.proof.write_bytes(b"local source")
        self.judgement = {"id": "P18-1", "device_seq": 18, "req_text": "容量不得低于100毫升", "verdict": "待确认",
                          "reason": "识别待确认", "v8_deviation": None,
                          "evidence": [{"file": str(self.proof), "page": 1, "snippet": "容量120毫升"}]}
        self.review = {"id": "P18-1", "device_seq": 18, "req_text": "容量不得低于100毫升", "verdict": "正偏离",
                       "status": "approved", "reviewed_by": "project-reviewer", "reviewed_at": "2026-11-24",
                       "reason": "逐条核实容量数值", "evidence": copy.deepcopy(self.judgement['evidence'])}

    def apply(self, decisions):
        with patch.object(reviews, "_load_reviews", return_value=decisions):
            return overlay.apply_overlay([self.judgement])[0]

    def test_new_project_fields_do_not_inherit_old_deadlines(self):
        project = {"project_name": "采购乙", "project_code": "B-8", "package_no": "8", "bidder_name": "乙方", "addressee": "采购人乙",
                   "delivery": "通知后75日内", "warranty": "验收后3年"}
        text = "\n".join(sections.letter(project, "2026年12月1日") + sections.warranty(project))
        self.assertIn("采购人乙", text)
        self.assertIn("包8", text)
        self.assertIn("75日", text)
        self.assertIn("3年", text)
        self.assertNotIn("30 日", text)
        self.assertNotIn("1 年", text)
        self.assertNotIn("示例", text)

    def test_quote_preserves_unpriced_form(self):
        self.assertEqual(sections.quote_placeholder({"project_name": "项目"}), "____")

    def test_quote_expands_each_parameter_without_copying_requirements_as_offers(self):
        devices = [{"seq": 8, "name": "仪器甲", "params": [{"text": "招标要求甲"}, {"text": "招标要求乙"}]},
                   {"seq": 11, "name": "仪器乙", "params": [{"text": "招标要求丙"}]}]
        index = {(8,1): {"verdict": "无偏离", "evidence": [{"file": str(self.proof), "page": 1, "snippet": "实际投标参数"}]},
                 (8,2): {"verdict": "待确认", "evidence": [{"file": str(self.proof), "page": 1, "snippet": "模糊证据"}]},
                 (11,1): {"verdict": "待确认", "offered_text": "识别侧显式提供参数"}}
        rows, groups = sections.quote_data(devices, index, {}, {8: {"qty":2,"unit":"台"}}, {"quote_placeholder":"____"})
        self.assertEqual(len(sections.QUOTE_HEADERS), 12)
        self.assertEqual(len(rows), 3)
        self.assertEqual(groups, [(8,1,2),(11,3,3)])
        self.assertEqual([row[4] for row in rows], ["招标要求甲","招标要求乙","招标要求丙"])
        self.assertEqual([row[5] for row in rows], ["实际投标参数","【待确认】","识别侧显式提供参数"])
        self.assertTrue(all(row[9:11] == ("____","____") for row in rows))

    def test_offered_parameter_excludes_source_signature_and_neighbouring_clause(self):
        self.judgement.update(param_n=8, req_text="电源：230V /50HZ;功率：560w;", verdict="无偏离")
        self.judgement['evidence'][0]['snippet'] = "上一参数2001等级2） 8 电源：230V /50HZ;功率：560w; 公司名称（公章）：供应商 日期：2026年10月19日"
        actual = sections.offered_parameter(self.judgement)
        self.assertIn("230V", actual)
        self.assertIn("560w", actual)
        self.assertNotIn("公司名称", actual)
        self.assertNotIn("日期", actual)
        self.assertNotIn("上一参数", actual)

    def test_brochure_default_retains_cited_proof_and_marks_selection_pending(self):
        confirm = Path(self.tmp.name)/'confirm.pdf';confirm.write_bytes(b'confirmation')
        brochure = Path(self.tmp.name)/'brochure.pdf';brochure.write_bytes(b'brochure')
        equipment={18:{'confirm':[confirm],'brochure':[brochure],'other':[]}}
        judgement={**self.judgement,'evidence':[{'file':str(brochure),'page':3,'snippet':'必要证明'}]}
        selected, report = sections.select_evidence_pages(equipment,{confirm:2,brochure:4},[judgement],{},Path(self.tmp.name))
        self.assertEqual(selected[confirm],[1,2])
        self.assertEqual(selected[brochure],[1,3])
        self.assertEqual(report['status'],'pending_selection')
        self.assertEqual(report['pending_devices'],[18])
        self.assertEqual(report['omitted_brochure_pages'][0]['pages'],[2,4])
        self.assertTrue(report['conflicts'])

    def test_configured_photo_preserves_physical_page_and_can_be_confirmed(self):
        brochure = Path(self.tmp.name)/'brochure.pdf';brochure.write_bytes(b'brochure')
        configured={'selections':[{'device_seq':18,'source_file':'brochure.pdf','page':2,'status':'confirmed'}]}
        selected, report = sections.select_evidence_pages({18:{'confirm':[],'brochure':[brochure],'other':[]}}, {brochure:4},[],configured,Path(self.tmp.name))
        self.assertEqual(selected[brochure],[2])
        self.assertEqual(report['status'],'confirmed')

    def test_selection_device_41_does_not_change_neighbour_device(self):
        a=Path(self.tmp.name)/'41'/'same.pdf';a.parent.mkdir();a.write_bytes(b'41')
        b=Path(self.tmp.name)/'42'/'same.pdf';b.parent.mkdir();b.write_bytes(b'42')
        configured={'selections':[{'device_seq':41,'source_file':'41/same.pdf','page':3,'status':'confirmed'}]}
        equipment={41:{'confirm':[],'brochure':[a],'other':[]},42:{'confirm':[],'brochure':[b],'other':[]}}
        selected,report=sections.select_evidence_pages(equipment,{a:3,b:2},[],configured,Path(self.tmp.name))
        self.assertEqual(selected[a],[3])
        self.assertEqual(selected[b],[1])
        self.assertEqual(report['pending_devices'],[42])

    def test_template_front_boundaries_are_removed_without_deleting_cover_spacing(self):
        from docx import Document
        from docx.enum.section import WD_SECTION
        doc=Document();spacing=doc.add_paragraph();doc.add_paragraph('投标文件');doc.add_section(WD_SECTION.NEW_PAGE);doc.add_section(WD_SECTION.NEW_PAGE)
        self.assertEqual(len(doc.sections),3)
        sections.clear_cover_section_breaks(doc)
        self.assertEqual(len(doc.sections),1)
        self.assertIn(spacing._p,list(doc.element.body))
        self.assertIn('投标文件',[p.text for p in doc.paragraphs])

    def test_page_profile_uses_twips_and_role_geometry_before_content(self):
        from docx import Document
        from docx.enum.section import WD_SECTION
        roles=['front','letter','quote','entity','performance','proof_and_business','technical_index','technical_attachments']
        profile={'sections':[]}
        for role in roles:
            landscape=role in ('quote','performance','technical_index')
            profile['sections'].append({'role':role,'page_width_twips':16838 if landscape else 11906,'page_height_twips':11906 if landscape else 16838,
               'top_margin_twips':1000,'bottom_margin_twips':1100,'left_margin_twips':1200,'right_margin_twips':1300,'header_distance_twips':0,'footer_distance_twips':624})
        doc=Document();sections.apply_section_profile(doc.sections[0],profile,'front')
        for role in roles[1:]:sections.apply_section_profile(doc.add_section(WD_SECTION.NEW_PAGE),profile,role)
        self.assertEqual(len(doc.sections),8)
        for section,record in zip(doc.sections,profile['sections']):
            self.assertEqual(section.page_width.twips,record['page_width_twips'])
            self.assertEqual(section.footer_distance.twips,624)
            self.assertEqual(section.header_distance.twips,0)
        self.assertEqual([section.page_width>section.page_height for section in doc.sections],[False,False,True,False,True,False,True,False])

    def test_product_quote_is_audited_without_duplicate_parameter_tables(self):
        from docx import Document
        parameter = {'n':1,'index':1,'text':self.judgement['req_text']}
        devices = [{'seq':18,'name':'仪器','params':[parameter]}]
        index = {(18,1):self.judgement}
        data,_ = sections.quote_data(devices,index,{}, {}, {'quote_placeholder':'____'})
        doc = Document();table=doc.add_table(rows=2,cols=12)
        for col,label in enumerate(sections.QUOTE_HEADERS):table.rows[0].cells[col].text=label
        for col,value in enumerate(data[0]):table.rows[1].cells[col].text=str(value)
        sections.append_quote_total(table, {'quote_placeholder':'____'})
        report=row_audit._audit_quote_table(table,devices,index)
        self.assertEqual(report['rows_checked'],1)
        self.assertIsNone(report['rate'])
        table.rows[1].cells[4].text='误接到其他设备的参数'
        with self.assertRaises(row_audit.VerdictJoinError):row_audit._audit_quote_table(table,devices,index)

    def test_layout_split_preserves_semantics_spans_and_total_row(self):
        from docx import Document
        digest=hashlib.sha256(self.proof.read_bytes()).hexdigest()
        text='电源220V；环境温度4-40℃。'
        parameter={'n':1,'index':1,'text':text,'sources':[{'file':str(self.proof),'page':1,'source_sha256':digest}]}
        devices=[{'seq':41,'name':'设备甲','params':[parameter]}]
        judgement={**self.judgement,'id':'new-id','device_seq':41,'req_text':text}
        index={(41,1):judgement}
        plan=[{'device_seq':41,'req_text':text,'source_file':str(self.proof),'source_sha256':digest,'source_page':1,'parts':['电源220V；','环境温度4-40℃。']}]
        rows,groups,mapping=sections.quote_data(devices,index,{}, {}, {'quote_placeholder':'____'},plan,return_mapping=True)
        self.assertEqual(len(rows),2)
        self.assertEqual(groups,[(41,1,2)])
        self.assertEqual([r['source_judgement_id'] for r in mapping],['new-id','new-id'])
        self.assertEqual(mapping[0]['span'][1],mapping[1]['span'][0])
        self.assertEqual(''.join(r['display_req_text'] for r in mapping),text)
        self.assertEqual(rows[0][4], '1 ' + plan[0]['parts'][0])
        self.assertEqual(rows[1][4], plan[0]['parts'][1])
        self.assertEqual([r[5] for r in rows],['【待确认】','【待确认】'])
        doc=Document();table=doc.add_table(rows=3,cols=12)
        for col,label in enumerate(sections.QUOTE_HEADERS):table.rows[0].cells[col].text=label
        for number,values in enumerate(rows,1):
            for col,value in enumerate(values):table.rows[number].cells[col].text=str(value)
        sections.append_quote_total(table,{'quote_placeholder':'____'})
        audit=row_audit._audit_quote_table(table,devices,index,plan)
        self.assertEqual(audit['rows_checked'],1)
        self.assertEqual(audit['display_rows_checked'],2)
        self.assertEqual(len(table.rows),4)
        self.assertEqual([cell.grid_span for cell in table.rows[-1]._tr.tc_lst],[9,3])
        self.assertEqual(table.rows[-1].cells[9].text,'____')
        plan[0]['parts']=['电源220V；','凭空添加内容']
        with self.assertRaises(ValueError):sections.quote_data(devices,index,{}, {}, {'quote_placeholder':'____'},plan)

    def test_plan_requires_confirmed_project_parameters(self):
        with self.assertRaises(ValueError):
            sections.plan_sections("service", {"plans": {}})
        self.assertEqual(sections.plan_sections("service", {"plans": {"service": [{"title": "6.3.2 响应", "body": ["2小时响应，24小时反馈，48小时到场"]}]}})[0][1],
                         ["2小时响应，24小时反馈，48小时到场"])

    def test_old_fixed_id_no_longer_changes_decision(self):
        self.assertEqual(self.apply([])["verdict"], "待确认")

    def test_approved_exact_source_can_change_decision(self):
        out = self.apply([self.review])
        self.assertEqual(out['verdict'], "正偏离")
        self.assertEqual(out['reviewed_decision']['reviewed_by'], "project-reviewer")

    def test_same_id_different_requirement_cannot_force_verdict(self):
        self.review['req_text'] = "相近但不同的招标条款"
        self.assertEqual(self.apply([self.review])['verdict'], "待确认")

    def test_changed_evidence_or_missing_original_cannot_force_verdict(self):
        self.review['evidence'][0]['page'] = 2
        self.assertEqual(self.apply([self.review])['verdict'], "待确认")
        self.review['evidence'] = copy.deepcopy(self.judgement['evidence'])
        self.proof.unlink()
        self.assertEqual(self.apply([self.review])['verdict'], "待确认")

    def test_review_must_match_source_digest_and_actual_file(self):
        digest = hashlib.sha256(self.proof.read_bytes()).hexdigest()
        self.judgement['evidence'][0]['source_sha256'] = digest
        self.assertEqual(self.apply([self.review])['verdict'], "待确认")
        self.review['evidence'][0]['source_sha256'] = digest
        self.assertEqual(self.apply([self.review])['verdict'], "正偏离")
        self.proof.write_bytes(b"replaced after recognition")
        self.assertEqual(self.apply([self.review])['verdict'], "待确认")

    def test_unapproved_or_ambiguous_review_remains_pending(self):
        self.review['status'] = 'draft'
        self.assertEqual(self.apply([self.review])['verdict'], "待确认")
        self.review['status'] = 'approved'
        self.assertEqual(self.apply([self.review, self.review])['verdict'], "待确认")

    def test_no_fixed_missing_equipment_exclusion_or_reference_score(self):
        self.judgement.update(device_seq=34, id='P34-1')
        self.assertFalse(self.apply([])['r10_excluded'])
        report = overlay.consistency()
        self.assertEqual(report['after']['n'], 1)
        self.assertEqual(report['excluded'], [])
        self.assertIsNone(report['after']['rate'])

    def test_external_recognition_preserves_orientation_without_ocr(self):
        source = ROOT / "tools/build_bid_r10.py"
        tree = ast.parse(source.read_text())
        func = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'render_image_file')
        mod = ast.Module(body=[func], type_ignores=[])
        namespace = {'ROOT':Path(self.tmp.name),'Path': Path, 'Image': Image, 'hashlib': hashlib, 'json': json, 'RECOGNITION_EXTERNAL': True, 'DESKEW_LOG': {}}
        def forbidden(*args, **kwargs):
            raise AssertionError("外部识别模式不得调用旋转或内部分类")
        namespace['r4_deskew'] = forbidden
        exec(compile(mod, str(source), 'exec'), namespace)
        image = Image.new('RGB', (23, 41), 'white');image.putpixel((0,0), (220,10,20))
        src = Path(self.tmp.name) / 'input.png';image.save(src)
        with patch.dict(sys.modules,{'page_asset_bridge':types.SimpleNamespace(load_page_asset=lambda *args:None)}):
            dest = namespace['render_image_file'](src, Path(self.tmp.name) / 'cache')
        with Image.open(dest) as actual:
            self.assertEqual(actual.size, (23,41))
            self.assertEqual(actual.getpixel((0,0)), (220,10,20))
        self.assertFalse(namespace['DESKEW_LOG'][dest.name]['applied'])

    def test_external_page_asset_is_embedded_without_second_rotation_or_fallback(self):
        source=ROOT/'tools/build_bid_r10.py';tree=ast.parse(source.read_text())
        func=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='render_image_file')
        def forbidden(*args,**kwargs):raise AssertionError('修正版图不得重新旋转')
        namespace={'ROOT':Path(self.tmp.name),'Path':Path,'Image':Image,'hashlib':hashlib,'json':json,'RECOGNITION_EXTERNAL':False,'DESKEW_LOG':{},'r4_deskew':forbidden}
        exec(compile(ast.Module(body=[func],type_ignores=[]),str(source),'exec'),namespace)
        src=Path(self.tmp.name)/'original.png';Image.new('RGB',(40,20),'white').save(src)
        corrected=Path(self.tmp.name)/'corrected.png';Image.new('RGB',(20,40),'red').save(corrected)
        fake=types.SimpleNamespace(load_page_asset=lambda *args:corrected)
        with patch.dict(sys.modules,{'page_asset_bridge':fake}):
            dest=namespace['render_image_file'](src,Path(self.tmp.name)/'cache')
        with Image.open(dest) as result:
            self.assertEqual(result.size,(20,40));self.assertEqual(result.getpixel((0,0)),(255,0,0))
        self.assertTrue(namespace['DESKEW_LOG'][dest.name]['page_asset_applied'])
        with Image.open(src) as original:self.assertEqual(original.size,(40,20))
        def invalid(*args):raise ValueError('bad asset SHA')
        with patch.dict(sys.modules,{'page_asset_bridge':types.SimpleNamespace(load_page_asset=invalid)}):
            with self.assertRaises(ValueError):namespace['render_image_file'](src,Path(self.tmp.name)/'cache')

    def test_pdf_page_asset_skips_original_pixmap_and_closes_source(self):
        source=ROOT/'tools/build_bid_r10.py';tree=ast.parse(source.read_text())
        func=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='render_pdf_pages')
        class PDF:
            page_count=1
            closed=False
            def __getitem__(self,index):raise AssertionError('存在修正版图时不得渲染原PDF')
            def close(self):self.closed=True
        pdf=PDF()
        def forbidden(*args,**kwargs):raise AssertionError('修正版不得重复处理')
        namespace={'ROOT':Path(self.tmp.name),'Path':Path,'Image':Image,'hashlib':hashlib,'json':json,'RECOGNITION_EXTERNAL':False,
                   'DESKEW_LOG':{},'r4_deskew':forbidden,'pymupdf':types.SimpleNamespace(open=lambda path:pdf)}
        exec(compile(ast.Module(body=[func],type_ignores=[]),str(source),'exec'),namespace)
        src=Path(self.tmp.name)/'original.pdf';src.write_bytes(b'local original')
        asset=Path(self.tmp.name)/'corrected.png';Image.new('RGB',(20,40),'red').save(asset)
        with patch.dict(sys.modules,{'page_asset_bridge':types.SimpleNamespace(load_page_asset=lambda *args:asset)}):
            paths=namespace['render_pdf_pages'](src,Path(self.tmp.name)/'cache')
        self.assertEqual(len(paths),1)
        with Image.open(paths[0]) as result:self.assertEqual(result.size,(20,40))
        self.assertTrue(pdf.closed)

    def test_picture_caption_keep_chain_stops_before_next_picture(self):
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH,WD_LINE_SPACING
        from docx.shared import Pt,Cm
        from docx.oxml.ns import qn
        source=ROOT/'tools/build_bid_r10.py';tree=ast.parse(source.read_text())
        functions=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in ('add_picture','add_caption')]
        namespace={'Path':Path,'Image':Image,'WD_ALIGN_PARAGRAPH':WD_ALIGN_PARAGRAPH,'WD_LINE_SPACING':WD_LINE_SPACING,
                   'Pt':Pt,'Cm':Cm,'EMBED_Q':0,'PIC_LOG':[],
                   'fit_picture_width_cm':lambda section,path,width,*,caption_reserve_cm=2.2:(6.0,{'eff_dpi':150}),
                   'add_run':lambda paragraph,text,**kwargs:paragraph.add_run(text)}
        exec(compile(ast.Module(body=functions,type_ignores=[]),str(source),'exec'),namespace)
        path=Path(self.tmp.name)/'proof.png';Image.new('RGB',(30,40),'white').save(path)
        original_hash=hashlib.sha256(path.read_bytes()).hexdigest()
        doc=Document()
        for number in (1,2):
            namespace['add_picture'](doc,path)
            namespace['add_caption'](doc,f'图 {number} 附件')
        saved=Path(self.tmp.name)/'pairs.docx';doc.save(saved);result=Document(saved)
        self.assertEqual(len(result.paragraphs),4)
        for picture,caption in zip(result.paragraphs[::2],result.paragraphs[1::2]):
            self.assertTrue(picture.paragraph_format.keep_with_next)
            self.assertTrue(picture.paragraph_format.keep_together)
            self.assertIs(caption.paragraph_format.keep_with_next,False)
            self.assertTrue(caption.paragraph_format.keep_together)
            self.assertIsNotNone(picture._p.pPr.find(qn('w:keepNext')))
            self.assertEqual(caption._p.pPr.find(qn('w:keepNext')).get(qn('w:val')),'0')
        self.assertEqual(result.inline_shapes[0].width,Cm(6.0))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),original_hash)


if __name__ == '__main__':
    unittest.main()

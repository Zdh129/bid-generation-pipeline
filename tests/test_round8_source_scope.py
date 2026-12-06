"""Deterministic source scope and physical-page lineage, independent of model APIs."""
import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge
import technical_response as response


class SourceScopeRound8Tests(unittest.TestCase):
    def page(self,text,page=1,**extra):
        return {'file':'技术参数确认函.pdf','source_file':'source/confirm.pdf','source_path':'/original/confirm.pdf',
                'source_sha256':'a'*64,'page':page,'kind':'confirm','source':'recognition_import',
                'verification_status':'auto_passed','needs_review':False,'text':text,**extra}

    def decide(self,text,pages):
        return judge.judge_one({'id':'scope','device_seq':83,'device':'测试设备','param_n':1,'star':False,'text':text},pages,[])

    def test_ph_range_resolution_and_precision_keep_their_own_subject(self):
        source='pH测量范围：-2.000...20.000\nmV：-2000~+2000mV\n温度：-30~130℃\n分辨率：pH 0.001/0.01/0.1pH（可调分辨率）\nmV：0.1/1mV\n精度：pH±0.002pH\nmV：±0.1（-500...500）'
        requirement='pH测量范围-2.000至20.000，pH分辨率0.001/0.01/0.1；'
        result=self.decide(requirement,[self.page(source)])
        self.assertEqual(result['verdict'],'无偏离')
        self.assertNotIn('mV',result['offered_text'])
        precision=self.decide('pH精度±0.002pH',[self.page(source)])
        self.assertEqual(precision['verdict'],'无偏离')
        self.assertEqual(precision['offered_source_text'],'精度：pH±0.002pH')
        actual=judge.extract_constraints('pH测量范围：-2.000...20.000\nmV：-2000~2000mV')
        self.assertEqual(actual[0]['unit'],'ph')

    def test_relative_absolute_precision_is_not_inferred_or_borrowed(self):
        for requirement,source in (
            ('相对pH精度±0.002','精度：pH±0.002pH'),
            ('绝对pH精度±0.002','相对pH精度±0.002pH'),
            ('相对pH精度±0.002','相对温度精度±0.002℃\npH精度±0.002pH'),
        ):
            with self.subTest(requirement=requirement,source=source):
                self.assertNotIn(self.decide(requirement,[self.page(source)])['verdict'],('无偏离','正偏离'))
        explicit=self.decide('相对pH精度±0.002pH',[self.page('相对pH精度±0.002pH')])
        self.assertEqual(explicit['verdict'],'无偏离')
        self.assertEqual(self.decide('相对湿度：≤80%',[self.page('相对湿度：≤80%')])['verdict'],'无偏离')

    def test_missing_resolution_options_or_another_objects_precision_do_not_pass(self):
        for source in (
            'pH测量范围：-2.000...20.000\n分辨率：pH 0.01/0.1pH',
            'pH测量范围：-2.000...20.000\n分辨率：mV 0.001/0.01/0.1mV',
            'mV测量范围：-2.000...20.000\n分辨率：mV 0.001/0.01/0.1mV',
        ):
            with self.subTest(source=source):
                result=self.decide('pH测量范围-2.000至20.000，pH分辨率0.001/0.01/0.1',[self.page(source)])
                self.assertNotIn(result['verdict'],('无偏离','正偏离'))
        self.assertNotIn(self.decide('相对pH精度±0.002',[self.page('精度：mV±0.002mV')])['verdict'],('无偏离','正偏离'))
        self.assertNotIn(self.decide('相对pH精度±0.002',[self.page('可选参数：\n精度：pH±0.002pH')])['verdict'],('无偏离','正偏离'))

    def test_next_field_name_cannot_be_the_previous_values_unit(self):
        for text in ('精度：pH±0.002\nmV：±0.1','测量范围：-2至20\nmV：-2000至2000'):
            with self.subTest(text=text):
                constraints=judge.extract_constraints(text)
                first=min(constraints,key=lambda item:item['pos'])
                self.assertNotEqual(first['unit'],'mv')

    def test_storage_methods_and_results_are_distinct_objects(self):
        source=self.page('8、测定方法储存：300个，结果储存：300个')
        result=self.decide('方法储存≥300个，结果存储≥3000个',[source])
        self.assertEqual(result['verdict'],'负偏离')
        self.assertEqual(result['offered_source_text'],'测定方法储存：300个，结果储存：300个')
        self.assertNotIn('3000',result['offered_text'])
        missing=self.decide('方法储存≥300个，结果存储≥3000个',[self.page('方法储存：3000个')])
        self.assertNotIn(missing['verdict'],('无偏离','正偏离'))

    def test_same_device_declared_compressor_type_is_not_borrowed_from_options(self):
        requirement='全封闭式活塞压缩机。'
        self.assertEqual(self.decide(requirement,[self.page('3.全封闭式涡旋式制冷压缩机。')])['verdict'],'负偏离')
        for text,extra in (
            ('可选全封闭式涡旋式制冷压缩机。',{}),
            ('其他型号：\n全封闭式涡旋式制冷压缩机。',{}),
            ('未采用涡旋式压缩机，采用活塞式压缩机。',{}),
            ('全封闭式涡旋式制冷压缩机。',{'kind':'brochure'}),
        ):
            with self.subTest(text=text):
                self.assertNotEqual(self.decide(requirement,[self.page(text,**extra)])['verdict'],'负偏离')

    def test_standard_configuration_is_explicit_and_optional_is_not(self):
        self.assertEqual(self.decide('主机1台',[self.page('标准配置\n主机1台')])['verdict'],'无偏离')
        self.assertNotIn(self.decide('主机1台',[self.page('可选标准配置\n主机1台')])['verdict'],('无偏离','正偏离'))

    def test_configuration_chain_requires_terminal_header_or_exact_hierarchy(self):
        pairs=[('二、配置清单：','1.主机1台。'),('12.主要配置清单：\n12.1 电源1根。','12.2 主机1台。')]
        for before,after in pairs:
            with self.subTest(before=before):
                pages=response.link_adjacent_source_pages([self.page(before),self.page(after,2)],83)
                result=self.decide('主机1台',pages)
                self.assertEqual(result['verdict'],'无偏离')
                proof=next(e['verified_configuration_item'] for e in result['evidence'] if e.get('verified_configuration_item'))
                self.assertEqual(proof['header_page'],1);self.assertEqual(proof['item_page'],2)
                self.assertEqual(result['evidence'][0]['page'],2)
                self.assertIn(result['evidence'][0]['snippet'],after)

    def test_configuration_chain_is_not_guessed_across_identity_gap_or_header_changes(self):
        base=[self.page('12.主要配置清单：\n12.1 电源1根。'),self.page('12.2 主机1台。',2)]
        for mutation in ('gap','sha','path','device','unverified','serial','other_header','optional','bare_json'):
            with self.subTest(mutation=mutation):
                pages=copy.deepcopy(base)
                if mutation=='gap':pages[1]['page']=3
                elif mutation=='sha':pages[1]['source_sha256']='b'*64
                elif mutation=='path':pages[1]['source_path']='/different.pdf'
                elif mutation=='device':pages[1]['device_seq']=84
                elif mutation=='unverified':pages[1]['needs_review']=True
                elif mutation=='serial':pages[1]['text']='12.3 主机1台。'
                elif mutation=='other_header':pages[1]['text']='三、其他说明\n12.2 主机1台。'
                elif mutation=='optional':pages[0]['text']='12.主要配置清单（可选）：\n12.1 电源1根。'
                elif mutation=='bare_json':pages[1]['_inherited_configuration_receipt']='{"kind":"configuration_continuation"}'
                if mutation=='bare_json':linked=pages
                else:linked=response.link_adjacent_source_pages(pages,83)
                self.assertNotIn(self.decide('主机1台',linked)['verdict'],('无偏离','正偏离'))

    def test_split_display_statement_cites_two_original_physical_pages(self):
        before='12、仪表IP54；具备开机自检；采用大于4英寸段码LCD'
        after='显示屏，方便观测；\n配置清单\n1.主机1台'
        pages=response.link_adjacent_source_pages([self.page(before),self.page(after,2)],83)
        result=self.decide('仪表IP54；具备开机自检；采用大于4英寸段码LCD显示屏，方便观测；',pages)
        self.assertEqual(result['verdict'],'无偏离')
        evidence=[e for e in result['evidence'] if e.get('verified_page_chain')]
        self.assertEqual({e['page'] for e in evidence},{1,2})
        self.assertIn(evidence[0]['snippet'],before);self.assertIn(evidence[1]['snippet'],after)

    def test_display_statement_parent_scope_is_bound_and_cannot_be_dropped(self):
        statement='12、仪表IP54；具备开机自检；采用大于4英寸段码LCD'
        after='显示屏，方便观测；'
        requirement='仪表IP54；具备开机自检；采用大于4英寸段码LCD显示屏，方便观测；'
        for parent in ('选配功能：','以下均为可选：','以下配置不提供：','本节功能均需另购：',
                       '以下均不供货：','以下均不配：','以下功能没有：','以下功能无法启用：','以下功能均无：'):
            with self.subTest(parent=parent):
                linked=response.link_adjacent_source_pages([self.page(parent+'\n'+statement),self.page(after,2)],83)
                self.assertNotIn(self.decide(requirement,linked)['verdict'],('无偏离','正偏离'))
        before='技术参数：\n'+statement
        linked=response.link_adjacent_source_pages([self.page(before),self.page(after,2)],83)
        combined=next(p for p in linked if p.get('_verified_page_chain_receipt'))
        proof=response.page_chain_receipt(combined)
        self.assertEqual(proof['inherited_context']['text'],'技术参数：\n')
        self.assertEqual(before[slice(*proof['inherited_context']['span'])],proof['inherited_context']['text'])
        forged=copy.deepcopy(combined);forged['_verified_page_chain_receipt']=str(forged['_verified_page_chain_receipt'])
        self.assertIsNone(response.page_chain_receipt(forged))
        self.assertNotIn(self.decide(requirement,[forged])['verdict'],('无偏离','正偏离'))
        for parent in ('不锈钢系统技术参数：','性能不低于本页参数：','数量不少于要求：','无油系统技术参数：'):
            with self.subTest(positive_parent=parent):
                linked=response.link_adjacent_source_pages([self.page(parent+'\n'+statement),self.page(after,2)],83)
                self.assertEqual(self.decide(requirement,linked)['verdict'],'无偏离')


if __name__=='__main__':unittest.main()

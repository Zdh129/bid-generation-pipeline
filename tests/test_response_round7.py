"""Typed typography and source-context inventory extraction, without reference answers."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge
import technical_response as response


class Round7ResponseTests(unittest.TestCase):
    def page(self,text):
        return {'file':'技术参数确认函.pdf','kind':'confirm','page':2,'source':'recognition_import',
                'source_file':'device/confirm.pdf','source_path':'/original/confirm.pdf',
                'source_sha256':'b'*64,'verification_status':'auto_passed','needs_review':False,'text':text}

    def decide(self,requirement,text):
        param={'id':'test-config','device_seq':81,'device':'测试设备','param_n':1,'star':False,'text':requirement}
        return judge.judge_one(param,[self.page(text)],[])

    def test_source_configuration_items_preserve_quantity_context_and_original(self):
        for requirement,source in (
            ('卤素水分仪1台；','二、仪器配置：\n1.卤素水分仪1台；\n2.显示屏1个'),
            ('天平主机1台。','配置：\n1.天平主机1台。\n2.电源线1套。'),
            ('说明书1套。','配置：\n1.天平主机1台。\n2.说明书1套。'),
            ('百分之一天平主机1台。','二、仪器配置\n1、百分之一天平主机 一台\n2、电源适配器 一个'),
            ('电源适配器1个。','二、仪器配置\n1、百分之一天平主机 一台\n2、电源适配器 一个'),
            ('6个样品池','4、配置要求：\n4.1 基本配置：\n浊度仪主机，6 个样品池、标准液\n4.2 可选配置：\nUSB模块1套'),
        ):
            with self.subTest(requirement=requirement):
                result=self.decide(requirement,source)
                self.assertEqual(result['verdict'],'无偏离')
                self.assertEqual(result['offered_text'],requirement)
                evidence=next(e for e in result['evidence'] if e.get('verified_configuration_item'))
                proof=evidence['verified_configuration_item']
                self.assertEqual(source[slice(*proof['item_span'])],evidence['snippet'])
                self.assertEqual(source[slice(*proof['context_span'])],proof['context_text'])
                self.assertIn(evidence['snippet'],result['offered_source_text'])

    def test_configuration_runtime_receipt_cannot_be_forged_or_detached(self):
        candidates=response.candidate_clauses('主机1台',[self.page('配置：\n1.主机1台。')])
        candidate=next(c for c in candidates if response.configuration_receipt(c))
        self.assertIsNotNone(response.configuration_receipt(candidate))
        for change in ({'text':'主机2台'},{'page':3},{'source_sha256':'c'*64},
                       {'_configuration_source_text':'配置：\n1.主机2台。'},
                       {'_configuration_quantity_receipt':str(candidate['_configuration_quantity_receipt'])}):
            with self.subTest(change=change):
                changed=copy.deepcopy(candidate);changed.update(change)
                self.assertIsNone(response.configuration_receipt(changed))
        forged=self.page('主机1台');forged.update(candidate)
        forged['text']='主机1台'
        self.assertFalse(response.candidate_clauses('主机1台',[forged]))

    def test_same_leaf_and_cross_leaf_quantity_conflicts_remain_pending(self):
        for source in ('配置：\n1.主机1台\n2.主机2台',
                       '配置：\n1.主机1台\n三、仪器配置：\n1.主机2台',
                       '配置：\n1.主机1台\n2.主机1套',
                       '以下均不提供\n配置：\n1.主机1台'):
            with self.subTest(source=source):
                self.assertNotEqual(self.decide('主机1台',source)['verdict'],'无偏离')

    def test_four_physical_range_shapes_use_only_requested_typography(self):
        for requirement,source in (
            ('电源要求：110—230 Vac，50/60 Hz；4节AA电池','电源要求：110~230 Vac，50/60 Hz；4节AA电池'),
            ('操作温度：0—50℃','操作温度：0~50℃'),
            ('湿度：非冷凝，0—90%（30℃），0—80%（40℃），0—70%（50℃）','湿度：非冷凝，0~90%（30℃），0~80%（40℃），0~70%（50℃）'),
            ('测量范围：0—1000 NTU','测量范围：0~1000 NTU'),
        ):
            with self.subTest(source=source):
                value,proof=response.format_source_response(requirement,source)
                self.assertEqual(value,requirement)
                self.assertTrue(proof['applied'])
                self.assertEqual(proof['source_fact_key_sha256'],proof['formatted_fact_key_sha256'])
                self.assertIn('physical_intervals',proof['typed_equivalence'])

    def test_chinese_enumeration_preserves_full_words_and_predicates(self):
        for requirement,source in (
            ('后悬挂式网格秤盘，降低气流干扰，获得快速.准确称量结果。','11、后悬挂式网格秤盘，降低气流干扰，获得快速、准确称量结果'),
            ('完全可拆卸.清洗的防风罩设计，实现快速清洁。','14、完全可拆卸、清洗的防风罩设计，实现快速清洁'),
            ('天平具有红.黄.绿三色颜色状态指示灯，能指示运行状态。','17、天平具有红、黄、绿三色颜色状态指示灯，能指示运行状态'),
        ):
            with self.subTest(requirement=requirement):
                result=self.decide(requirement,source)
                self.assertEqual(result['verdict'],'无偏离')
                self.assertEqual(result['offered_text'],requirement)
                self.assertIn('、',result['offered_source_text'])

    def test_enumeration_whitespace_order_does_not_regress_existing_full_claim(self):
        requirement='运行功能：定值运行.定时运行. 自动停止。'
        source='运行功能：定值运行.定时运行.自动停止'
        result=self.decide(requirement,source)
        self.assertEqual(result['verdict'],'无偏离')
        self.assertEqual(result['offered_text'],requirement)


if __name__=='__main__':unittest.main()

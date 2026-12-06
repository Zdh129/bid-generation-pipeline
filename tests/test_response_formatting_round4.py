"""已证来源句的排版转换；不替换实际数值、单位、测试条件或证据。"""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge
from technical_response import format_source_response,presentation_fact_key


class ResponseFormattingRound4Tests(unittest.TestCase):
    def decide(self,requirement,source,**extra):
        pages=[{'file':'本次确认函.pdf','page':3,'kind':'confirm','source':'text_layer',
                'source_sha256':'source-sha','verification_status':'auto_passed','text':source,**extra}]
        param={'id':'new-clause','device_seq':91,'device':'本项目设备','param_n':1,'star':False,'text':requirement}
        return judge.judge_one(param,pages,judge.parse_explicit_deviations(pages))

    def test_same_facts_use_requested_field_layout_and_freeze_original(self):
        requirement='数据接口：USB、LAN、RS232；'
        source='数据接口\nUSB,LAN,RS232'
        result=self.decide(requirement,source)
        self.assertEqual(result['verdict'],'无偏离')
        self.assertEqual(result['offered_text'],requirement)
        self.assertEqual(result['offered_source_text'],source)
        self.assertEqual(result['evidence'][0]['snippet'],source)
        self.assertEqual(result['offered_components'][0]['text'],source)
        self.assertEqual(result['evidence'][0]['source_sha256'],'source-sha')
        metadata=result['response_format']
        self.assertTrue(metadata['applied'])
        self.assertEqual(metadata['source_fact_key_sha256'],metadata['formatted_fact_key_sha256'])

    def test_terminal_punctuation_does_not_change_proven_scalar_value(self):
        result=self.decide('最高压力：8bar；','最高压力：8bar')
        self.assertEqual(result['offered_text'],'最高压力：8bar；')
        self.assertEqual(result['offered_source_text'],'最高压力：8bar')

    def test_better_or_worse_number_is_never_replaced_by_requested_number(self):
        for actual in ('180','80'):
            with self.subTest(actual=actual):
                source='流量：'+actual+'ml/min'
                result=self.decide('流量：≥100ml/min；',source)
                self.assertEqual(result['offered_text'],source)
                self.assertFalse(result['response_format']['applied'])

    def test_inequality_unit_case_decimal_and_numeric_separators_are_not_erased(self):
        for requirement,source in (
            ('流量：≥100ml/min；','流量：>100ml/min'),
            ('功率：10MW；','功率：10mW'),
            ('精度：0.01mg；','精度：0.1mg'),
            ('精度：1.00mg；','精度：1.0mg'),
            ('稀释比例：1:100；','稀释比例：1100'),
            ('规格：2，5，10ml；','规格：2510ml'),
        ):
            with self.subTest(requirement=requirement,source=source):
                actual,metadata=format_source_response(requirement,source)
                self.assertEqual(actual,source)
                self.assertFalse(metadata['applied'])
                self.assertNotEqual(presentation_fact_key(requirement),presentation_fact_key(source))

    def test_two_sample_conditions_and_extra_qualifications_are_not_discarded(self):
        for requirement,source in (
            ('重复性（2g）：≤0.05%；','重复性（10g）：≤0.05%'),
            ('测量范围：0-40%；','测量范围：0-40%（因样品种类而异）'),
            ('带干燥机（非耗材）；','带干燥机'),
            ('数据接口：USB、LAN、RS232；','数据接口：USB、LAN'),
        ):
            with self.subTest(requirement=requirement):
                actual,metadata=format_source_response(requirement,source)
                self.assertEqual(actual,source)
                self.assertFalse(metadata['applied'])

    def test_internal_relationships_lists_and_repeated_statements_are_not_inserted(self):
        for requirement,source in (
            ('混合比例：A:B；','混合比例：AB'),
            ('检测对象：A；B；','检测对象：AB'),
            ('接口：USB；LAN；','接口：USBLAN'),
            ('接口：USB；LAN；','接口：USB LAN'),
            ('接口：USB；接口：LAN；','接口：USBLAN'),
            ('配置：主机；主机；','配置：主机'),
            ('7 英寸显示屏；','英寸显示屏'),
        ):
            with self.subTest(requirement=requirement,source=source):
                actual,metadata=format_source_response(requirement,source)
                self.assertEqual(actual,source)
                self.assertFalse(metadata['applied'])
                self.assertNotEqual(presentation_fact_key(requirement),presentation_fact_key(source))

    def test_explicit_field_boundaries_are_preserved_across_newline_layout(self):
        requirement='电源：230V；功率：40W。'
        source='电源：230V\n功率：40W'
        actual,metadata=format_source_response(requirement,source)
        self.assertEqual(actual,requirement)
        self.assertTrue(metadata['applied'])

    def test_negative_context_and_unverified_sources_never_gain_formatted_claim(self):
        requirement='数据接口：USB、LAN、RS232；'
        for prefix in ('不满足','无法保证','不支持'):
            with self.subTest(prefix=prefix):
                source=prefix+requirement
                result=self.decide(requirement,source)
                self.assertEqual(result['verdict'],'无证据待确认')
                self.assertIn(prefix,result['offered_text'])
                self.assertFalse(result['response_format']['applied'])
        result=self.decide(requirement,requirement,verification_status='unverified')
        self.assertEqual(result['verdict'],'无证据待确认')
        self.assertIsNone(result['offered_text'])
        self.assertFalse(result['response_format']['applied'])

    def test_semantic_judge_also_preserves_unit_case_and_internal_relations(self):
        for requirement,source in (
            ('输出功率：1 MW','输出功率：1 mW'),
            ('额定电流：1MA','额定电流：1mA'),
            ('电压：1MV','电压：1mV'),
            ('压力：1MPa','压力：1mPa'),
            ('接口：USB、LAN','接口：USBLAN'),
            ('混合比例：A:B','混合比例：AB'),
        ):
            with self.subTest(requirement=requirement,source=source):
                result=self.decide(requirement,source)
                self.assertNotIn(result['verdict'],('无偏离','响应','正偏离'))
                self.assertFalse(result['response_format']['applied'])

    def test_conflicting_vacuum_claim_does_not_become_requested_statement(self):
        result=self.decide('最大真空度：＞400 KPa。',
                           '真空压力：0 - 85 KPa（并联）、0 - 95 KPa（串联）可调。\n最大真空度：＞400 KPa。')
        self.assertEqual(result['verdict'],'负偏离')
        self.assertTrue(result['source_conflict'])
        self.assertIn('95',result['offered_text'])
        self.assertFalse(result['response_format']['applied'])

    def test_segment_result_freezes_source_text_and_does_not_mutate_parent(self):
        parent=self.decide('流量：≥100ml/min；压力：8bar；','流量：80ml/min；压力：8bar')
        snapshot=copy.deepcopy(parent)
        result=judge.response_for_segment(parent,'压力：8bar；')
        self.assertEqual(result['semantic_verdict'],'负偏离')
        self.assertEqual(result['verdict'],'无偏离')
        self.assertEqual(result['offered_text'],'压力：8bar；')
        self.assertEqual(result['offered_source_text'],'压力：8bar')
        self.assertTrue(result['response_format']['applied'])
        self.assertTrue(result['evidence'])
        self.assertEqual(parent,snapshot)


if __name__=='__main__':unittest.main()

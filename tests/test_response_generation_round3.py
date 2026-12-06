"""正文取值、完整声明与分段独立结论；所有输入均为明确的实际来源文本。"""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import judge_deviations as judge
from technical_response import candidate_clauses, complete_statement_in


class ResponseGenerationRound3Tests(unittest.TestCase):
    def page(self, text, **extra):
        return {'file':'本项目技术参数确认函.pdf','page':2,'kind':'confirm','source':'text_layer',
                'source_sha256':'source-sha-preserved','verification_status':'auto_passed','text':text,**extra}

    def decide(self, req, text):
        pages = [self.page(text)]
        return judge.judge_one({'id':'new-project-clause','device_seq':91,'device':'仪器',
                               'param_n':1,'star':False,'text':req}, pages, judge.parse_explicit_deviations(pages))

    def test_actual_prefix_oil_free_and_dewpoint_is_not_cut_at_keyword(self):
        result=self.decide('100％无油压缩空气，压力露点低至-40°C;',
                           '2\n100％无油压缩空气压力露点低至-50°C;，\n3\n储气罐容积：25L')
        self.assertEqual(result['verdict'],'正偏离')
        self.assertIn('100％无油',result['offered_text'])
        self.assertIn('-50°C',result['offered_text'])
        self.assertNotIn('25L',result['offered_text'])

    def test_missing_nonconsumable_qualification_stays_pending(self):
        result=self.decide('带吸附式干燥机（非耗材），可长期循环吸收压缩空气水分；',
                           '变压吸附干燥机，可长期循环吸收压缩空气水分；')
        self.assertEqual(result['verdict'],'无证据待确认')
        self.assertTrue(result['offered_text'].startswith('变压吸附'))
        self.assertNotIn('非耗材',result['offered_text'])

    def test_internal_tank_value_is_preserved_before_capacity_keyword(self):
        result=self.decide('具有内置5L 的大容量储水箱，无需经常添加去离子水；',
                           '具有内置5L 的大容量储水箱，外置20L 水箱，自\n动补水；无需经常添加去离子水')
        self.assertEqual(result['verdict'],'无偏离')
        self.assertIn('内置5L',result['offered_text'])
        self.assertIn('外置20L',result['offered_text'])

    def test_table_linebreak_and_delimiter_variants_keep_complete_statement(self):
        for req, source in (
            ('测量原理:9 个干涉滤光片','测量原理\n9个干涉滤光片'),
            ('数据接口：USB、LAN、RS232','数据接口\nUSB,LAN,RS232'),
            ('重现性：色度（x，y）+/-0.0004（去离子水）','重现性\n色度(x,y)\n+/-0.0004(去离子水),△E 0.4'),
        ):
            with self.subTest(requirement=req):
                result=self.decide(req,source)
                self.assertEqual(result['verdict'],'无偏离')
                self.assertEqual(result['evidence'][0]['page'],2)
                self.assertEqual(result['evidence'][0]['source_sha256'],'source-sha-preserved')

    def test_complete_fields_may_be_in_different_source_order(self):
        result=self.decide('可读性：0.01mg/0.1mg。准确度等级：I 级',
                           '3、准确度等级：Ⅰ级\n2、可读性：0.01mg/0.1mg')
        self.assertEqual(result['verdict'],'无偏离')
        self.assertIn('Ⅰ级',result['offered_source_text'])

    def test_missing_one_field_or_changed_decimal_is_never_full_statement(self):
        self.assertFalse(complete_statement_in('数据接口：USB、LAN、RS232','数据接口\nUSB,LAN'))
        self.assertFalse(complete_statement_in('重现性：±0.0004','重现性：±0.004'))
        self.assertFalse(complete_statement_in('可读性：0.01mg。准确度等级：I级','可读性：0.01mg'))
        result=self.decide('数据接口：USB、LAN、RS232','数据接口\nUSB,LAN')
        self.assertEqual(result['verdict'],'无证据待确认')
        result=self.decide('可读性：0.01mg。准确度等级：I级','可读性：0.01mg')
        self.assertEqual(result['verdict'],'无证据待确认')

    def test_negated_or_unverified_statement_does_not_pass(self):
        self.assertFalse(complete_statement_in('支持数据导出','不支持数据导出'))
        self.assertFalse(complete_statement_in('数据接口：USB、LAN','无数据接口：USB、LAN'))
        self.assertEqual(candidate_clauses('数据接口：USB、LAN',
                          [self.page('数据接口：USB、LAN',verification_status='unverified')]),[])

    def test_literal_extraction_preserves_explicit_negative_context(self):
        req='数据接口：USB、LAN、RS232'
        for prefix in ('不满足','无法保证','不支持'):
            with self.subTest(prefix=prefix):
                source=prefix+req
                self.assertFalse(complete_statement_in(req,source))
                result=self.decide(req,source)
                self.assertEqual(result['verdict'],'无证据待确认')
                self.assertEqual(result['offered_text'],source)
                self.assertIn(prefix,result['evidence'][0]['snippet'])

    def test_seconds_word_and_open_bound_are_compared_without_rewriting_offer(self):
        result=self.decide('测量时间：不超过30s','测量时间\n少于30秒')
        self.assertEqual(result['verdict'],'无偏离')
        self.assertIn('少于30秒',result['offered_text'])
        self.assertEqual(judge.compare_numeric('测量时间：少于30s','测量时间：30秒')[0],'负偏离')

    def test_count_unit_and_thousands_separator_are_not_ignored(self):
        result=self.decide('数据存储：不小于100000 个测量数据','数据存储\n100,000个测量数据')
        self.assertEqual(result['verdict'],'无偏离')
        self.assertIn('100,000个测量数据',result['offered_text'])
        result=self.decide('数据存储：不小于100000 个测量数据','数据存储\n90000个测量数据')
        self.assertEqual(result['verdict'],'负偏离')

    def test_different_count_categories_cannot_substitute_for_measurement_data(self):
        result=self.decide('数据存储：不小于100000 个测量数据','数据存储\n200000个色度参比值')
        self.assertEqual(result['verdict'],'无证据待确认')

    def test_cubic_unit_is_complete_and_actual_shortfall_stays_negative(self):
        self.assertEqual(self.decide('内腔容积：不小于0.08m³','内腔容积：0.15m³')['verdict'],'正偏离')
        self.assertEqual(self.decide('内腔容积：不小于0.08m³','内腔容积：0.05m³')['verdict'],'负偏离')

    def test_partial_segment_does_not_include_adjacent_field_on_same_line(self):
        candidates=candidate_clauses('压力：8bar',[self.page('流量：80ml/min；压力：8bar；功率：40W')])
        self.assertEqual(candidates[0]['text'],'压力：8bar')

    def test_reference_temperature_is_not_sensor_accuracy_or_working_range(self):
        for req in ('温度：±0.3℃','温度：-5-105℃'):
            with self.subTest(requirement=req):
                result=self.decide(req,'参比温度：20 ˚C和25 ˚C\n温度补偿\n自动/手动')
                self.assertEqual(result['verdict'],'无证据待确认')
                self.assertIsNone(result['offered_text'])

    def test_numeric_specification_is_preferred_over_marketing_heading(self):
        result=self.decide('重复性：0.05%（2g样品）','• 至高准确性和重复性\n• 快速获得结果\n重复性 (2 g 样品)\n0.05%')
        self.assertIn('0.05%',result['offered_text'])
        self.assertNotIn('至高',result['offered_text'])

    def test_thousands_count_is_not_mistaken_for_item_number(self):
        result=self.decide('数据存储：不小于100000 个测量数据','数据存储\n100000 个测量数据')
        self.assertEqual(result['verdict'],'无偏离')
        self.assertIn('100000 个测量数据',result['offered_text'])

    def test_different_sample_weights_are_not_conflicting_performance_values(self):
        source='重复性 (sd)(2 g 样品)\n0.05%\n重复性 (sd)(10 g 样品)\n0.01%'
        result=self.decide('重复性（样品量2g）：≤0.05%',source)
        self.assertEqual(result['verdict'],'无偏离')
        self.assertFalse(result['source_conflict'])
        self.assertIn('2 g 样品',result['offered_text'])
        self.assertNotIn('10 g 样品',result['offered_text'])
        unknown=self.decide('重复性（样品量5g）：≤0.05%',source)
        self.assertEqual(unknown['verdict'],'无证据待确认')

    def test_power_negative_does_not_spread_to_unknown_environment_segment(self):
        power='电源要求：100-240 V / 50-60 Hz, 9 V DC；'
        environment='环境温度：4-40℃；相对湿度：5％-80％'
        result=self.decide(power+environment,'电源\n100...240V/50...60Hz/12V DC')
        self.assertEqual(result['verdict'],'负偏离')
        snapshot=copy.deepcopy(result)
        electrical=judge.response_for_segment(result,power)
        ambient=judge.response_for_segment(result,environment)
        self.assertEqual(electrical['verdict'],'负偏离')
        self.assertIn('12V DC',electrical['offered_text'])
        self.assertEqual(ambient['verdict'],'无证据待确认')
        self.assertEqual(ambient['offered_text'],'【待确认】')
        self.assertEqual(ambient['semantic_verdict'],'负偏离')
        self.assertEqual(result,snapshot)

    def test_proven_good_sibling_does_not_inherit_parent_negative(self):
        req='流量：≥100ml/min；压力：8bar'
        result=self.decide(req,'流量：80ml/min；压力：8bar')
        self.assertEqual(result['verdict'],'负偏离')
        response=judge.response_for_segment(result,'压力：8bar')
        self.assertEqual(response['verdict'],'无偏离')
        self.assertEqual(response['offered_text'],'压力：8bar')
        self.assertEqual(response['semantic_verdict'],'负偏离')

    def test_full_clause_keeps_effective_review_and_unknown_segment_is_rejected(self):
        result=self.decide('流量：≥100ml/min；压力：8bar','流量：180ml/min；压力：8bar')
        result['verdict']='正偏离'
        result['reviewed_decision']={'status':'approved','reason':'本项目逐条复核'}
        full=judge.response_for_segment(result)
        self.assertEqual(full['verdict'],'正偏离')
        self.assertTrue(full['is_full_requirement'])
        with self.assertRaisesRegex(ValueError,'完整原文'):
            judge.response_for_segment(result,'无关条款：50W')
        partial=judge.response_for_segment(result,'流量：≥100ml/min；',positive_as_no_deviation=True)
        self.assertEqual(partial['verdict'],'无偏离')
        self.assertTrue(partial['project_expression_policy_applied'])


if __name__=='__main__':
    unittest.main()

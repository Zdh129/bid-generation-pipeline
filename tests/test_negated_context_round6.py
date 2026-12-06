"""Literal facts retain source predicates; numbers cannot override an absence claim."""
import unittest

from judge_deviations import judge_one
from technical_response import candidate_clauses, complete_statement_in


class NegatedContextTests(unittest.TestCase):
    def decide(self, requirement, source):
        param = {'id':'guard','device_seq':99,'device':'测试','param_n':1,'star':False,'text':requirement}
        pages = [{'file':'确认函.pdf','page':1,'kind':'confirm','source':'text_layer',
                  'verification_status':'auto_passed','needs_review':False,'text':source}]
        return judge_one(param,pages,[])

    def test_negating_predicate_is_retained_not_cropped(self):
        requirement = '数据自动存储功能'
        for source in ('本型号未配备数据自动存储功能','本型号不具有数据自动存储功能',
                       '数据自动存储功能未配备','未配备\n数据自动存储功能',
                       '数据自动存储功能：无','本型号没有数据自动存储功能'):
            with self.subTest(source=source):
                result = self.decide(requirement,source)
                self.assertNotIn(result['verdict'],('无偏离','正偏离'))
                self.assertIn(source,result['offered_source_text'])
                self.assertFalse(result['response_format']['applied'])
                self.assertFalse(complete_statement_in(requirement,source))

    def test_numeric_candidate_does_not_bypass_absence(self):
        result = self.decide('额定流量：≥100ml/min','未提供额定流量：≥200ml/min')
        self.assertNotIn(result['verdict'],('无偏离','正偏离'))
        self.assertIn('未提供',result['offered_source_text'])

    def test_other_field_negation_does_not_reach_literal(self):
        result = self.decide('数据自动存储功能','无线通信：未配置；具备数据自动存储功能。')
        self.assertEqual(result['verdict'],'无偏离')
        self.assertEqual(result['offered_source_text'],'具备数据自动存储功能')

    def test_material_condition_and_numeric_operators_are_not_absence(self):
        for requirement in ('不锈钢材质工作室','环境：无腐蚀性气体','流量：不低于100ml/min',
                            '压力：不高于100kPa'):
            with self.subTest(requirement=requirement):
                self.assertEqual(self.decide(requirement,requirement)['verdict'],'无偏离')

    def test_unrelated_marketing_subclause_is_not_missing_feature(self):
        requirement = '使用温度范围：培养：RT+5-80℃；干燥：80-300℃'
        source = '用户不同的实验要求，调节所需风量，从而对各类样品进行烘干或培养。\n'+requirement
        self.assertEqual(self.decide(requirement,source)['verdict'],'无偏离')

    def test_hierarchy_number_and_star_are_not_performance_values(self):
        for requirement,source in (('检出限：满足相关食品安全国家标准要求','★检出限：满足相关食品安全国家标准要求'),
                                   ('TDS：±0.5%F.S','7.2 TDS：±0.5%F.S')):
            with self.subTest(source=source):
                self.assertEqual(self.decide(requirement,source)['verdict'],'无偏离')

    def test_different_output_streams_do_not_contradict_each_other(self):
        nitrogen = '氮气流量≥1000ml/min；露点<-65℃；输出压力：15-100psi可调。'
        air = '零级空气流量≥3.5L/min；零级空气露点<-35℃；输出压力：15-100psi可调。'
        for requirement in (nitrogen,air):
            with self.subTest(requirement=requirement):
                result = self.decide(requirement,nitrogen+'\n'+air)
                self.assertEqual(result['verdict'],'无偏离')
                self.assertFalse(result['source_conflict'])

    def test_temperature_endpoint_is_not_uniformity_tolerance(self):
        result = self.decide('温度均匀性≤±2.5℃','温度范围RT+10→300℃\n温度均匀性：±2.0%')
        self.assertEqual(result['verdict'],'无证据待确认')
        self.assertNotIn('公差更松',result['reason'])
        self.assertNotIn('300',result['offered_text'] or '')

    def test_previous_numbered_requirement_is_not_negation_context(self):
        requirement = '水平控制功能，在天平处于非水平状态时会发出警告'
        result = self.decide(requirement,'17.不少于四级用户管理设置\n18.'+requirement)
        self.assertEqual(result['verdict'],'无偏离')
        self.assertNotIn('用户管理',result['offered_source_text'])


if __name__ == '__main__':
    unittest.main()

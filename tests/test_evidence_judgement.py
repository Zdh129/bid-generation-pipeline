"""数值边界、来源语境和逐条投标值的回归测试，不依赖对照答案。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge
from technical_response import display_offer,candidate_clauses
import bid_r9b_fixes as project_overlay


class EvidenceJudgementTests(unittest.TestCase):
    def page(self,text,file='技术参数确认函.pdf',kind='confirm',**extra):
        return {'file':file,'page':1,'text':text,'kind':kind,'source':'text_layer','verification_status':'auto_passed',**extra}

    def decide(self,requirement,pages):
        param={'id':'new-project-clause','device_seq':91,'device':'本次设备','param_n':1,'star':False,'text':requirement}
        return judge.judge_one(param,pages,judge.parse_explicit_deviations(pages))

    def test_strict_greater_does_not_accept_equal_bare_value(self):
        self.assertEqual(judge.compare_numeric('流量：>100ml/min','流量：100ml/min')[0],'负偏离')

    def test_same_strict_bound_is_not_reduced_to_equal_bare_value(self):
        self.assertEqual(judge.compare_numeric('流量：>100ml/min','流量：>100ml/min')[0],'响应')

    def test_closed_lower_bound_does_not_prove_open_lower_bound(self):
        self.assertEqual(judge.compare_numeric('流量：>100ml/min','流量：≥100ml/min')[0],'负偏离')

    def test_strict_less_does_not_accept_equal_value(self):
        self.assertEqual(judge.compare_numeric('误差：<2nm','误差：2nm')[0],'负偏离')

    def test_real_small_improvement_is_not_hidden_by_relative_tolerance(self):
        self.assertEqual(judge.compare_numeric('流量：≥100ml/min','流量：100.0001ml/min')[0],'正偏离')

    def test_opposite_inequality_cannot_prove_required_bound(self):
        self.assertIsNone(judge.compare_numeric('流量：≥100ml/min','流量：≤200ml/min')[0])

    def test_partial_numeric_coverage_does_not_pass_whole_clause(self):
        verdict,note=judge.compare_numeric('流量：≥100ml/min；压力：≥8bar','流量：100ml/min')
        self.assertIsNone(verdict)
        self.assertIn('1/2',note)

    def test_one_point_inside_range_does_not_prove_whole_range(self):
        self.assertIsNone(judge.compare_numeric('测量范围：1-40%','测量范围：20%')[0])

    def test_positive_pressure_is_not_compared_to_vacuum(self):
        self.assertIsNone(judge.compare_numeric('最大真空度：>400kPa','最大压力：>500kPa')[0])

    def test_concrete_vacuum_range_overrides_conflicting_restatement(self):
        page=self.page('真空压力：0 - 85 KPa（并联）、0 - 95 KPa（串联）可调。\n最大压力：>500 KPa。\n最大真空度：>400 KPa。')
        result=self.decide('最大真空度：>400 KPa。',[page])
        self.assertEqual(result['verdict'],'负偏离')
        self.assertTrue(result['source_conflict'])
        self.assertTrue(result['needs_project_confirmation'])
        self.assertIn('95',result['offered_text'])
        self.assertNotEqual(result['offered_text'],'最大真空度：>400 KPa。')

    def test_power_actual_value_and_missing_environment_stay_distinct(self):
        page=self.page('FE28 FE38\n电源\n100...240V/50...60Hz/12V DC\n屏幕\n4.3英寸',file='产品彩页.pdf',kind='brochure')
        requirement='电源要求：100-240 V / 50-60 Hz, 9 V DC；环境温度：4-40℃；相对湿度：5％-80％'
        result=self.decide(requirement,[page])
        self.assertEqual(result['verdict'],'负偏离')
        self.assertIn('12V DC',result['offered_text'])
        self.assertIn('12V DC',display_offer(result,'电源要求：100-240 V / 50-60 Hz, 9 V DC；'))
        self.assertEqual(display_offer(result,'环境温度：4-40℃；相对湿度：5％-80％'),'【待确认】')

    def test_explicit_deviation_reads_offered_column_not_requirement_column(self):
        page=self.page('1 流量：≥100ml/min\n1 流量：80ml/min\n正偏离',file='技术偏离表.pdf')
        result=self.decide('流量：≥100ml/min',[page])
        self.assertEqual(result['verdict'],'负偏离')
        self.assertIn('80ml/min',result['offered_text'])
        self.assertNotIn('≥100',result['offered_text'])

    def test_explicit_positive_label_is_tied_to_same_source_row(self):
        page=self.page('8 数据储存：＞2000组\n8 数据存储：3000个色度测量值\n正偏离\n9 显示方式：数字显示\n9 显示方式：数字显示\n无偏离',file='技术偏离表.pdf')
        result=self.decide('数据储存：＞2000组',[page])
        self.assertEqual(result['verdict'],'正偏离')
        self.assertEqual(result['offered_text'],'数据存储：3000个色度测量值')
        self.assertEqual(self.decide('显示方式：数字显示',[page])['verdict'],'无偏离')

    def test_whole_product_declaration_does_not_fill_missing_parameter(self):
        result=self.decide('最大压力：≥8bar',[self.page('本公司承诺所有设备完全符合全部技术要求。')])
        self.assertEqual(result['verdict'],'无证据待确认')
        self.assertIsNone(result['offered_text'])

    def test_unrelated_automation_does_not_change_manual_valve(self):
        requirement='设计有储气罐手动排污阀；'
        result=self.decide(requirement,[self.page('设计有储气罐手动排污阀\n系统自动运行，无需人工干预。')])
        self.assertEqual(result['verdict'],'无偏离')
        self.assertNotEqual(result['verdict'],'正偏离')

    def test_automatic_valve_is_not_unapproved_positive_policy(self):
        result=self.decide('设计有储气罐手动排污阀；',[self.page('设计有储气罐全自动排污阀。')])
        self.assertEqual(result['verdict'],'无证据待确认')

    def test_missing_nonconsumable_word_is_not_proven_negative(self):
        result=self.decide('吸附式干燥机（非耗材）',[self.page('变压吸附式干燥机。')])
        self.assertEqual(result['verdict'],'无证据待确认')

    def test_unverified_source_does_not_enter_candidate_response(self):
        page=self.page('最大压力：≥8bar',verification_status='unverified')
        self.assertEqual(candidate_clauses('最大压力：≥8bar',[page]),[])
        self.assertEqual(self.decide('最大压力：≥8bar',[page])['verdict'],'无证据待确认')

    def apply_policy(self, verdict, policy=None, reviews=None, **extra):
        judgement={'id':'independent-clause','device_seq':91,'req_text':'流量：≥100ml/min',
                   'verdict':verdict,'offered_text':'流量：180ml/min','evidence':[],**extra}
        with patch.object(project_overlay,'load_project',return_value={'deviation_policy':policy or {}}), \
             patch.object(project_overlay,'_load_reviews',return_value=reviews or []):
            return project_overlay.apply_overlay([judgement])[0]

    def test_positive_expression_policy_is_opt_in_and_keeps_actual_offer(self):
        self.assertEqual(self.apply_policy('正偏离')['verdict'],'正偏离')
        policy={'positive_as_no_deviation':True,'source':'本项目用户已确认'}
        result=self.apply_policy('正偏离',policy)
        self.assertEqual(result['verdict'],'无偏离')
        self.assertEqual(result['offered_text'],'流量：180ml/min')
        self.assertEqual(result['deviation_policy_applied']['before'],'正偏离')
        self.assertEqual(project_overlay.POLICY_LOG[0]['source'],'本项目用户已确认')

    def test_expression_policy_never_upgrades_negative_pending_or_source_conflict(self):
        policy={'positive_as_no_deviation':True}
        for verdict,flags in [('负偏离',{}),('无证据待确认',{}),('待确认',{}),
                              ('正偏离',{'source_conflict':True}),
                              ('正偏离',{'needs_project_confirmation':True})]:
            with self.subTest(verdict=verdict,flags=flags):
                result=self.apply_policy(verdict,policy,**flags)
                self.assertEqual(result['verdict'],verdict)
                self.assertNotIn('deviation_policy_applied',result)

    def test_explicit_approved_review_has_priority_over_expression_policy(self):
        review={'id':'independent-clause','device_seq':91,'req_text':'流量：≥100ml/min',
                'verdict':'正偏离','status':'approved','reason':'逐条来源已复核'}
        with patch.object(project_overlay,'review_matches',return_value=(True,'exact match')):
            result=self.apply_policy('正偏离',{'positive_as_no_deviation':True},[review])
        self.assertEqual(result['verdict'],'正偏离')
        self.assertEqual(result['reviewed_decision'],review)
        self.assertNotIn('deviation_policy_applied',result)


if __name__=='__main__':unittest.main()

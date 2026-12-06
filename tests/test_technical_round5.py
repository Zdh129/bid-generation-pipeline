"""通道速率及闭合单指标的来源边界；不改来源数值、单位或条件。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge
from technical_response import presentation_fact_key


class TechnicalRound5Tests(unittest.TestCase):
    def decide(self,requirement,source,peers=None):
        p={'id':'new-project-clause','device_seq':91,'device':'仪器','param_n':1,'star':False,'text':requirement}
        pages=[{'file':'技术参数确认函.pdf','page':1,'kind':'confirm','source':'recognition_import',
                'verification_status':'auto_passed','source_sha256':'unchanged-source-sha','text':source}]
        return judge.judge_one(p,pages,[],peer_requirements=peers)

    def test_three_scan_rates_preserve_mode_values_and_source_inequalities(self):
        req='扫描速度：快速：≧15 通道/S，中速：≧3 通道/S，慢速：≧1 通道/S；'
        source='扫描速度：快速：≥15通道/S,中速：≥3通道/S,慢速：≥1通道/S;'
        result=self.decide(req,source)
        self.assertEqual(result['verdict'],'无偏离')
        self.assertEqual(result['offered_text'],req)
        self.assertEqual(result['offered_source_text'],source)
        self.assertEqual(result['evidence'][0]['snippet'],source)
        self.assertEqual([c['unit'] for c in judge.extract_constraints(req)],['通道/s']*3)
        self.assertTrue(result['response_format']['applied'])

    def test_modes_and_missing_constraints_cannot_borrow_another_mode_rate(self):
        req='扫描速度：快速：≥15通道/S，中速：≥3通道/S，慢速：≥1通道/S'
        insufficient=self.decide(req,'扫描速度：快速：≥3通道/S，中速：≥15通道/S，慢速：≥1通道/S')
        self.assertEqual(insufficient['verdict'],'负偏离')
        missing=self.decide(req,'扫描速度：快速：≥15通道/S，中速：≥3通道/S')
        self.assertEqual(missing['verdict'],'无证据待确认')
        wrong_unit=self.decide('扫描速度：≥15通道/S','扫描速度：≥15台/S')
        self.assertEqual(wrong_unit['verdict'],'无证据待确认')

    def test_unit_whitespace_and_math_glyphs_preserve_strict_boundary(self):
        self.assertEqual(judge.compare_numeric('快速：≧15通道/S','快速：≥15通道 /\nS')[0],'响应')
        self.assertEqual(judge.compare_numeric('快速：>15通道/S','快速：15通道/S')[0],'负偏离')
        self.assertEqual(presentation_fact_key('快速：≧15通道/S；'),presentation_fact_key('快速：≥15通道/S'))
        self.assertNotEqual(presentation_fact_key('快速：>15通道/S'),presentation_fact_key('快速：≥15通道/S'))

    def test_closed_scalar_stops_only_at_exact_independent_official_peer(self):
        peer='定值运行，定时运行，自动停止，带定时等待功能'
        source='温度分布精度：±2.0%\n'+peer+'\n★容积230L'
        result=self.decide('温度分布精度：±2.5%',source,[peer,'容积230-300L'])
        self.assertEqual(result['verdict'],'正偏离')
        self.assertEqual(result['offered_source_text'],'温度分布精度：±2.0%')
        self.assertEqual(result['offered_text'],'温度分布精度：±2.0%')
        self.assertEqual(result['evidence'][0]['snippet'],'温度分布精度：±2.0%')
        self.assertFalse(result['response_format']['applied'])

    def test_unknown_following_text_is_not_dropped_without_explicit_peer_context(self):
        source='温度分布精度：±2.0%\n定值运行，自动停止'
        for peers in (None,['定值运行，定时运行，自动停止']):
            with self.subTest(peers=peers):
                result=self.decide('温度分布精度：±2.5%',source,peers)
                self.assertIn('定值运行，自动停止',result['offered_source_text'])

    def test_multiline_sample_or_environment_condition_is_retained(self):
        peer='定值运行，定时运行，自动停止'
        for condition in ('（在20℃、样品2g条件下）','样品2g，环境20℃','仅适用于规定样品，不适用于其它样品'):
            with self.subTest(condition=condition):
                result=self.decide('温度分布精度：±2.5%','温度分布精度：±2.0%\n'+condition+'\n'+peer,[peer,condition])
                self.assertIn(condition,result['offered_source_text'])
                self.assertFalse(result['response_format']['applied'])


if __name__=='__main__':unittest.main()

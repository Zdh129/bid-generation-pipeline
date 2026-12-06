"""Independent source-claim QA: long literal matches retain negating predicates."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge


class IndependentLongClaimNegationGuards(unittest.TestCase):
    def decide(self, requirement, source):
        param={'id':'independent-long','device_seq':91,'device':'独立测试设备',
               'param_n':1,'star':False,'text':requirement}
        pages=[{'file':'确认函.pdf','kind':'confirm','page':1,'source':'text_layer',
                'source_sha256':'a'*64,'verification_status':'auto_passed',
                'needs_review':False,'text':source}]
        return judge.judge_one(param,pages,[])

    def test_long_absent_feature_is_not_turned_into_present_feature(self):
        for requirement,source in (
            ('数据自动存储功能','未配备数据自动存储功能'),
            ('数据自动存储功能','不具有数据自动存储功能'),
            ('不锈钢材质工作室','未采用不锈钢材质工作室'),
        ):
            with self.subTest(source=source):
                result=self.decide(requirement,source)
                self.assertNotIn(result['verdict'],('无偏离','正偏离'))
                self.assertFalse(result['response_format']['applied'])

    def test_positive_feature_names_and_numeric_bound_wording_remain_usable(self):
        for requirement,source in (
            ('数据自动存储功能','具备数据自动存储功能'),
            ('不锈钢材质工作室','不锈钢材质工作室'),
            ('流量：不低于100ml/min','流量：不低于100ml/min'),
            ('环境：无腐蚀性气体','环境：无腐蚀性气体'),
        ):
            with self.subTest(source=source):
                result=self.decide(requirement,source)
                self.assertEqual(result['verdict'],'无偏离')
                self.assertTrue(result['evidence'])


if __name__=='__main__':
    unittest.main()

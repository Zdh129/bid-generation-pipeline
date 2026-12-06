"""The final decision must preserve source-only availability/usage limitations."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from judge_deviations import judge_one


class SourceLimitsRound10(unittest.TestCase):
    def decide(self, requirement, source):
        return judge_one({'id':'scope','device_seq':91,'device':'仪器','param_n':1,
                          'star':False,'text':requirement},
                         [{'file':'已核技术参数确认函.pdf','page':1,'kind':'confirm',
                           'text':source,'verification_status':'auto_passed','needs_review':False}], [])

    def test_source_only_limitations_never_become_positive_through_old_paths(self):
        for source in ('隔板架：4件（仅供参考）','隔板架：4件（需另购）',
                       '隔板架：4件，未提供','以下均不供货：\n隔板架：4件',
                       '本页仅供参考：\n技术参数：\n隔板架：4件',
                       '选配功能：\n技术参数：\n隔板架：4件',
                       '隔板架：4件\n仅适用于展示样机',
                       '隔板架：4件；\n仅用于展示样机',
                       '流量：200ml/min（典型）',
                       '流量：200ml/min\n测试条件：仅在20℃条件下'):
            with self.subTest(source=source):
                req='流量：200ml/min' if '流量' in source else '隔板架：4件'
                result=self.decide(req,source)
                self.assertNotIn(result['verdict'], ('无偏离','正偏离'))
                self.assertTrue(result['source_limitations'])
                if '仅' in source:
                    self.assertIn('仅', result['offered_source_text'])

    def test_same_qualifier_required_by_request_and_later_independent_section_are_preserved(self):
        for requirement,source in (
            ('流量：200ml/min（典型）','流量：200ml/min（典型）'),
            ('流量：200ml/min（仅在20℃条件下）','流量：200ml/min（仅在20℃条件下）'),
            ('隔板架：4件','附属品：\n隔板架：4件\n可增加配置：打印机'),
            ('不锈钢材料制成的主机1台','不锈钢材料制成的主机1台'),
        ):
            with self.subTest(requirement=requirement):
                self.assertEqual(self.decide(requirement,source)['verdict'], '无偏离')


if __name__ == '__main__':
    unittest.main()

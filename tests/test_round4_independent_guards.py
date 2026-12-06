# 企业标识与账号均为虚构测试值，仅检验标签、归属及冲突关系。
"""Independent QA: presentation cannot create an unproven relation/list."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from technical_response import format_source_response
from entity_source_bridge import extract_profile
import judge_deviations as judge


class IndependentPresentationGuards(unittest.TestCase):
    def test_missing_symbolic_ratio_is_not_just_field_layout(self):
        source = '混合比例：AB'
        result, meta = format_source_response('混合比例：A:B；', source)
        self.assertEqual(result, source)
        self.assertFalse(meta['applied'])

    def test_missing_list_separator_cannot_create_two_supported_items(self):
        for requirement, source in (
            ('检测对象：A；B；', '检测对象：AB'),
            ('接口：USB；LAN；', '接口：USBLAN'),
            ('标识：A。B；', '标识：AB'),
        ):
            with self.subTest(requirement=requirement):
                result, meta = format_source_response(requirement, source)
                self.assertEqual(result, source)
                self.assertFalse(meta['applied'])

    def test_number_relation_unit_and_condition_remain_full_source_facts(self):
        for requirement, source in (
            ('流量：≥100ml/min；', '流量：180ml/min'),
            ('功率：10MW；', '功率：10mW'),
            ('重复性（2g）：≤0.05%；', '重复性（10g）：≤0.05%'),
            ('带干燥机（非耗材）；', '带干燥机'),
            ('精度：1.00mg；', '精度：1.0mg'),
        ):
            with self.subTest(requirement=requirement):
                result, meta = format_source_response(requirement, source)
                self.assertEqual(result, source)
                self.assertFalse(meta['applied'])

    def test_safe_sentence_end_and_explicit_field_newline_can_format(self):
        for requirement, source in (
            ('最大正弦激振力（peak）：10kN；', '最大正弦激振力（peak）：10kN'),
            ('最高压力：8bar；', '最高压力\n8bar'),
        ):
            with self.subTest(requirement=requirement):
                result, meta = format_source_response(requirement, source)
                self.assertEqual(result, requirement)
                self.assertTrue(meta['applied'])
                self.assertEqual(meta['source_fact_key_sha256'], meta['formatted_fact_key_sha256'])


class IndependentEntityConflictGuards(unittest.TestCase):
    def test_repeated_same_owner_labels_with_conflicting_values_stay_missing(self):
        for field, text in (
            ('bank_account', '付款人全称：甲公司\n付款人账号：1234567890\n付款人账号：9876543210'),
            ('business_license_number',
             '兹证明\n甲公司\n统一社会信用代码:TEST00000000000001\n'
             '兹证明\n甲公司\n统一社会信用代码:TEST00000000000003'),
        ):
            with self.subTest(field=field):
                inventory = [{'role': 'bidder_attachment', 'source_file': 'proof.pdf',
                    'path': '/tmp/proof.pdf', 'source_sha256': 'a' * 64,
                    'pages': [{'page': 2, 'text': text, 'source': 'text_layer',
                               'needs_review': False, 'verification_status': 'auto_passed'}]}]
                result = extract_profile(inventory, '甲公司', Path('/tmp'))
                self.assertNotIn(field, result['entity_profile'])
                conflict = next(c for c in result['conflicts'] if c['field'] == field)
                self.assertEqual(len(conflict['candidates']), 2)


class IndependentShortSourceGuards(unittest.TestCase):
    def test_exact_verified_same_unit_and_complete_list_are_still_usable(self):
        for text in ('输出功率：1 MW', '接口：USB、LAN', '混合比例：A:B'):
            with self.subTest(text=text):
                param = {'id': 'independent-exact', 'device_seq': 91,
                    'device': '独立测试设备', 'param_n': 1, 'star': False, 'text': text}
                pages = [{'file': 'confirmation.pdf', 'page': 1, 'kind': 'confirm',
                    'source': 'text_layer', 'source_sha256': 'a' * 64,
                    'verification_status': 'auto_passed', 'needs_review': False, 'text': text}]
                result = judge.judge_one(param, pages, judge.parse_explicit_deviations(pages))
                self.assertEqual(result['verdict'], '无偏离')
                self.assertEqual(result['offered_text'], text)
                self.assertTrue(result['evidence'])

    def test_real_judgement_preserves_unit_case_and_internal_value_structure(self):
        for requirement, source in (
            ('输出功率≥1 MW', '输出功率1 mW'),
            ('输出功率：1 MW', '输出功率：1 mW'),
            ('额定电流：1MA', '额定电流：1mA'),
            ('接口：USB、LAN', '接口：USBLAN'),
            ('混合比例：A:B', '混合比例：AB'),
        ):
            with self.subTest(requirement=requirement, source=source):
                param = {'id': 'independent-unit', 'device_seq': 91,
                    'device': '独立测试设备', 'param_n': 1, 'star': False, 'text': requirement}
                pages = [{'file': 'confirmation.pdf', 'page': 1, 'kind': 'confirm',
                    'source': 'text_layer', 'source_sha256': 'a' * 64,
                    'verification_status': 'auto_passed', 'needs_review': False, 'text': source}]
                result = judge.judge_one(param, pages, judge.parse_explicit_deviations(pages))
                self.assertNotIn(result['verdict'], ('无偏离', '正偏离'))
                self.assertFalse(result['response_format']['applied'])

    def test_negative_short_claim_never_loses_its_context_and_becomes_positive(self):
        for requirement, source in (
            ('单模块传感器', '未采用单模块传感器'),
            ('水平控制系统。', '未配置水平控制系统'),
            ('水平控制系统。', '不具有水平控制系统'),
            ('6 个样品池', '无6 个样品池'),
            ('6 个样品池', '没有6 个样品池'),
        ):
            with self.subTest(source=source):
                param = {'id': 'independent-short', 'device_seq': 91,
                    'device': '独立测试设备', 'param_n': 1, 'star': False, 'text': requirement}
                pages = [{'file': 'confirmation.pdf', 'page': 1, 'kind': 'confirm',
                    'source': 'text_layer', 'source_sha256': 'a' * 64,
                    'verification_status': 'auto_passed', 'needs_review': False, 'text': source}]
                result = judge.judge_one(param, pages, judge.parse_explicit_deviations(pages))
                self.assertNotIn(result['verdict'], ('无偏离', '正偏离'))
                self.assertFalse(result['response_format']['applied'])


if __name__ == '__main__':
    unittest.main()

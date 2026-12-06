"""Independent black-box source-field/feature approval boundaries for R10."""
from pathlib import Path
import json
import hashlib
import re
import sys
import tempfile
from copy import deepcopy
import unicodedata
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import judge_deviations as judge


def compact(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', value or '')).rstrip(';；。.')


class IndependentSourceClaim(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='independent-source-claim-')
        self.addCleanup(self.temporary.cleanup)
        self.counter = 0

    def page(self, text, *, trusted=True, **changes):
        import fitz
        self.counter += 1
        path = Path(self.temporary.name) / f'local-confirm-{self.counter}.pdf'
        with fitz.open() as pdf:
            physical = pdf.new_page()
            physical.insert_text((40, 50), text, fontname='china-s', fontsize=10)
            pdf.save(path)
        page = {'file': path.name, 'source_file': 'device91/' + path.name,
                'source_path': str(path), 'source_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                'device_seq': 91, 'page': 1, 'kind': 'confirm', 'source': 'recognition_import',
                'verification_status': 'auto_passed', 'needs_review': False,
                'source_hash_verified': True, 'text': text, **changes}
        if trusted:
            from source_claims import attest_source_page
            page = attest_source_page(page)
        return page

    def decide(self, requirement, source, *, trusted=True, **changes):
        return judge.judge_one({'id': 'independent-source-claim', 'device_seq': 91,
            'device': 'independent equipment', 'param_n': 1, 'star': False, 'text': requirement},
            [self.page(source, trusted=trusted, **changes)], [])

    def assert_unapproved(self, requirement, source, **changes):
        result = self.decide(requirement, source, **changes)
        self.assertNotIn(result['verdict'], ('无偏离', '正偏离'))
        return result

    def test_projection_uses_the_complete_closed_value_not_the_role_header(self):
        for value in ['90度剥离夹具1套', '胶带取样器1套（5组）']:
            for ordinal in ['', '1、']:
              with self.subTest(value=value,ordinal=ordinal):
                result = self.decide(value, ordinal + '夹具名称及数量：' + value + '；')
                self.assertEqual(result['verdict'], '无偏离')
                self.assertEqual(compact(result['offered_text']), compact(value))
                self.assertIn('夹具名称及数量', json.dumps(result['evidence'], ensure_ascii=False))

    def test_independent_optional_section_does_not_change_the_preceding_included_field(self):
        result = self.decide('隔板架：4件', '附属品：\n隔板：2件\n隔板架：4件\n可增加配置：\n打印机、WIFI控制模块。')
        self.assertEqual(result['verdict'], '无偏离')
        self.assertEqual(compact(result['offered_text']), compact('隔板架：4件'))
        self.assertIn('可增加配置', json.dumps(result['evidence'], ensure_ascii=False))

    def test_parent_optional_or_non_supply_scope_cannot_escape_through_numeric_fallback(self):
        for parent in ['可选配置：', '以下均为选配：', '以下均不供货：', '以下均不配：',
                       '以下功能没有：', '本节无法提供：', '本页仅供参考：', '本组内容需另购：']:
            with self.subTest(parent=parent):
                self.assert_unapproved('隔板架：4件', parent + '\n隔板架：4件')

    def test_value_suffix_reference_and_negative_qualification_stays_attached(self):
        for suffix in ['（仅供参考）', '（选配）', '（需另购）', '：无', '，未提供', '，不作为供货承诺']:
            with self.subTest(suffix=suffix):
                self.assert_unapproved('隔板架：4件', '隔板架：4件' + suffix)

    def test_closure_does_not_discard_group_count_load_rating_model_or_use(self):
        pairs = [
            ('胶带取样器1套（5组）', '胶带取样器1套（4组）'),
            ('1000N力传感器1个', '50N力传感器1个'),
            ('50N力传感器1个，用于HD-B609B-S配套90度剥离试验', '50N力传感器1个，用于HD-604-S配套90度剥离试验'),
            ('1000N力传感器1个，用于HD-604-S配套瓶盖拉拔力试验', '1000N力传感器1个，用于HD-604-S配套90度剥离试验'),
        ]
        for requirement, value in pairs:
            with self.subTest(requirement=requirement, value=value):
                result = self.assert_unapproved(requirement, '夹具名称及数量：' + value)
                self.assertNotEqual(compact(result.get('offered_text')), compact(requirement))

    def test_wrong_or_optional_property_does_not_prove_automatic_wavelength_setting(self):
        for source in ['温度设定：自动设定', '波长设定：手动设定', '其他型号：\n波长设定：自动设定',
                       '可选功能：\n波长设定：自动设定', '波长设定：自动设定（仅供参考）']:
            with self.subTest(source=source):
                self.assert_unapproved('自动设定波长', source)

    def test_partial_or_optional_function_does_not_prove_named_calibration(self):
        for source in ['基线校准：自动校准', '基线校准：手动校准', '基线校准：一键自动校准（选配）',
                       '以下均不提供：\n基线校准：一键自动校准']:
            with self.subTest(source=source):
                self.assert_unapproved('具有一键自动校准功能', source)

    def test_touchscreen_alias_does_not_infer_display_role_lcd_or_hmi(self):
        source = '4、大尺寸彩页触摸屏操作。'
        for wrong in ['触摸屏材质：钢化玻璃', '外接可选触摸屏操作。', '其他型号：\n大尺寸触摸屏操作。',
                      '本机无触摸屏，可连接外置控制器。']:
            with self.subTest(source=wrong):
                self.assert_unapproved('显示屏为触控屏', wrong)
        for requirement in ['显示屏为LCD触控屏', '显示屏为HMI触控屏', '显示屏为7英寸触控屏']:
            with self.subTest(requirement=requirement):
                self.assert_unapproved(requirement, source)

    def test_json_api_approval_or_hypothesis_cannot_replace_the_local_raw_property(self):
        pretend = {'approved': True, 'verification_status': 'human_verified', 'canonical_body': '自动设定波长',
                   'source_sha256': 'b' * 64, 'source_span': [0, 8]}
        for key in ['verified_source_claim', '_local_source_claim_receipt', '_source_claim_receipt']:
            with self.subTest(key=key):
                self.assert_unapproved('自动设定波长', '温度设定：自动设定', trusted=False, **{key: pretend})

    def test_local_field_factory_rejects_bare_json_and_serialized_authority(self):
        import source_claims as claims
        raw = self.page('夹具名称及数量：胶带取样器1套（5组）；', trusted=False)
        requirement = '胶带取样器1套（5组）'
        self.assertIsNone(claims.build_field_claim(requirement, raw))
        page = claims.attest_source_page(raw)
        self.assertIsNotNone(claims.build_field_claim(requirement, page))
        page['_local_source_page_receipt'] = str(page['_local_source_page_receipt'])
        self.assertIsNone(claims.build_field_claim(requirement, page))
        for receipt_class in [claims.LocalSourcePageReceipt, claims.LocalSourceClaimReceipt]:
            with self.subTest(receipt_class=receipt_class):
                with self.assertRaises(TypeError): receipt_class('{}')

    def test_signed_page_or_candidate_cannot_change_identity_or_value(self):
        import source_claims as claims
        requirement = '胶带取样器1套（5组）'
        page = self.page('夹具名称及数量：胶带取样器1套（5组）；')
        candidate = claims.build_field_claim(requirement, page); proof = claims.source_claim_receipt(candidate)
        for mutation in [{'text': page['text'] + '\n选配'}, {'page': True}, {'page': 2},
                         {'device_seq': 92}, {'source_sha256': '0' * 64}, {'source_file': 'another.pdf'},
                         {'kind': 'brochure'}, {'_projection_source_page': True}]:
            with self.subTest(mutation=mutation):
                changed = dict(page, **mutation)
                self.assertIsNone(claims.build_field_claim(requirement, changed))
                self.assertFalse(claims.replay_field_claim(requirement, [changed], proof, candidate['text']))
        altered = dict(candidate, text='胶带取样器1套（6组）')
        self.assertIsNone(claims.source_claim_receipt(altered))
        self.assertFalse(claims.replay_field_claim({'text': requirement, 'device_seq': 92}, [page], proof, candidate['text']))

    def test_local_factory_refuses_parent_denial_even_before_the_final_judge_guard(self):
        import source_claims as claims
        for parent in ['以下均不配：', '本节未配：', '本页不作为供货承诺：', '本页仅供参考：',
                       '招标要求：', '采购要求：', '以下均无：']:
            with self.subTest(parent=parent):
                page = self.page(parent + '\n夹具名称及数量：胶带取样器1套（5组）；')
                self.assertIsNone(claims.build_field_claim('胶带取样器1套（5组）', page))

    def test_model_hypotheses_do_not_change_a_local_claim_or_approve_required_columns(self):
        import source_claims as claims
        requirement = '胶带取样器1套（5组）'
        page = self.page('夹具名称及数量：胶带取样器1套（5组）；')
        candidate = claims.build_field_claim(requirement, page); proof = claims.source_claim_receipt(candidate)
        for guess in ['胶带取样器2套', '已批准', '不提供']:
            changed = dict(page, model_hypothesis=guess, approved=True)
            actual = claims.build_field_claim(requirement, changed)
            self.assertEqual(claims.source_claim_receipt(actual), proof)
        required = dict(page, source_column='required')
        self.assertIsNone(claims.build_field_claim(requirement, required))


if __name__ == '__main__':
    unittest.main()

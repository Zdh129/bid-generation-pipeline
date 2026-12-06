import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from prepare_generation_inputs import _brand_model
from entity_source_bridge import extract_profile, merge_profile


def corpus(text, *, filename='彩页.pdf', reviewed=True):
    return {'seq': 1, 'file': filename, 'source_file': filename, 'source_sha256': 'a'*64,
            'kind': 'confirm', 'page_texts': [{'page': 1, 'text': text, 'source': 'text_layer',
                'state': 'text_layer', 'verification_status': 'auto_passed' if reviewed else 'unverified',
                'needs_review': not reviewed}]}


class BrandSourceTests(unittest.TestCase):
    def test_numbered_product_labels_are_not_lost(self):
        result = _brand_model(1, [corpus('设备品牌：测试制造厂\n3、投标型号：TEST-100')])
        self.assertEqual((result['brand'],result['model']), ('测试制造厂','TEST-100'))

    def test_verified_unique_labels_resolve_with_provenance(self):
        result = _brand_model(1, [corpus('品牌：测试制造厂\n型号：TEST-100\n温度：100℃')])
        self.assertEqual(result['brand'], '测试制造厂')
        self.assertEqual(result['model'], 'TEST-100')
        self.assertEqual(result['model_candidates'][0]['sources'][0]['labelled_text'], '型号：TEST-100')

    def test_conflicting_or_unverified_values_and_filename_alone_stay_pending(self):
        for records in ([corpus('说明文字', filename='TEST-100.pdf')],
                        [corpus('型号：TEST-100', reviewed=False)],
                        [corpus('型号：TEST-100'), corpus('型号：TEST-200')],
                        [corpus('型号：TEST-100'), corpus('型号：TEST-200', reviewed=False)]):
            with self.subTest(records=records):
                self.assertEqual(_brand_model(1, records)['model'], '【待确认】')


class EntitySourceTests(unittest.TestCase):
    def test_performance_summary_fills_only_explicit_aggregate_fields(self):
        record = {'role': 'bidder_attachment', 'source_file': 'summary.pdf', 'path': '/tmp/summary.pdf',
                  'source_sha256': 'a'*64, 'pages': [{'page': 1, 'source': 'text_layer',
                      'needs_review': False, 'verification_status': 'auto_passed', 'text':
                      '1份类似业绩一览表\n序号\n项目类型\n业主\n合同签订时间\n合同金额\n发票金额\n开票时间\n1\n设备销售\n测试用户\n有限公司\n2024年3月\n1000000.00\n1000000.00\n2024-5-14\n'}]}
        rows = extract_profile([record], '测试公司', Path('/tmp'))['performances']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['client_name']['value'], '测试用户有限公司')
        self.assertEqual(rows[0]['invoice_total']['value'], '1000000.00')
        self.assertNotIn('project_name', rows[0])
        self.assertNotIn('invoice_number', rows[0])
        self.assertNotIn('invoice_amount', rows[0])
        record['pages'][0]['text'] = record['pages'][0]['text'].replace('1份', '2份')
        self.assertEqual(extract_profile([record], '测试公司', Path('/tmp'))['performances'], [])

    def test_entity_binding_explicit_precedence_and_stale_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root/'proof.pdf'; source.write_bytes(b'fixture source')
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            record = {'role': 'bidder_attachment', 'source_file': 'proof.pdf', 'path': str(source),
                      'source_sha256': digest, 'pages': [{'page': 1, 'source': 'text_layer',
                          'needs_review': False, 'verification_status': 'auto_passed', 'text':
                          '法定代表人身份证明\n单位名称：\n测试公司\n地址：\n测试路9号\n姓名：测试人\n性别：\n女\n职务：总经理\n身份证号码：000000199001010001\n系\n测试公司\n的法定代表人。'}]}
            data = extract_profile([record], '测试公司', root)
            self.assertEqual(data['entity_profile']['legal_representative']['id_number']['value'], '000000199001010001')
            self.assertEqual(extract_profile([record], '其他公司', root)['entity_profile'], {})
            path = root/'profile.json'; path.write_text(json.dumps(data))
            project = merge_profile({'bidder_name': '测试公司', 'entity_profile': {'registered_address': '明确配置地址'}}, path, root)
            self.assertEqual(project['entity_profile']['registered_address'], '明确配置地址')
            source.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, '来源已变化'):
                merge_profile({'bidder_name': '测试公司'}, path, root)

    def test_unverified_source_cannot_fill_fields(self):
        record = {'role': 'bidder_attachment', 'pages': [{'needs_review': True,
            'verification_status': 'unverified', 'text': '法定代表人身份证明\n单位名称：测试公司\n姓名：测试人'}]}
        self.assertEqual(extract_profile([record], '测试公司', Path('/tmp'))['entity_profile'], {})


if __name__ == '__main__':
    unittest.main()

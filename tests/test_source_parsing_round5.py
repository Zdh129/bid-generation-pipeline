"""样品条件标签及偏离表右列解析，保持原字串与严格条款绑定。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge


class SourceParsingRound5Tests(unittest.TestCase):
    def page(self,text,filename='技术参数确认函.pdf'):
        return {'file':filename,'page':1,'kind':'confirm','source':'recognition_import',
                'verification_status':'auto_passed','source_sha256':'unchanged-original','text':text}

    def decide(self,req,source,filename='技术参数确认函.pdf'):
        page=self.page(source,filename)
        return judge.judge_one({'id':'new-clause','device_seq':91,'device':'仪器','param_n':1,'star':False,'text':req},
                               [page],judge.parse_explicit_deviations([page]))

    def test_percentage_after_sample_qualifier_is_repeatability_not_sample_value(self):
        source='4、重复性（sd）2g样品：0.05%；\n5、重复性（sd）10g样品：0.01%；'
        for mass,value in [('2','0.05'),('10','0.01')]:
            with self.subTest(mass=mass):
                result=self.decide(f'重复性（sd）({mass}g)：≤{value}%',source)
                self.assertEqual(result['verdict'],'无偏离')
                self.assertIn(mass+'g样品',result['offered_source_text'])
                self.assertIn(value+'%',result['offered_source_text'])
                percent=[c for c in judge.extract_constraints(result['offered_source_text']) if c['unit']=='%']
                self.assertEqual(percent[0]['label'],'重复性')

    def test_two_and_ten_gram_values_cannot_be_swapped_or_borrowed(self):
        source='重复性（sd）2g样品：0.05%；\n重复性（sd）10g样品：0.01%；'
        result=self.decide('重复性（sd）(2g)：≤0.01%',source)
        self.assertEqual(result['verdict'],'负偏离')
        self.assertIn('2g样品：0.05%',result['offered_source_text'])
        absent=self.decide('重复性（sd）(2g)：≤0.05%','重复性（sd）10g样品：0.01%；')
        self.assertEqual(absent['verdict'],'无证据待确认')

    def test_deviation_parser_does_not_rewrite_original_range_dash(self):
        source='2.测量范围：0–500\n2.测量范围：0–500\n无偏离'
        page=self.page(source,'技术偏离表.pdf')
        records=judge.parse_explicit_deviations([page])
        self.assertEqual(records[0]['requirement_text'],'测量范围：0–500')
        self.assertEqual(records[0]['offered_text'],'测量范围：0–500')
        result=self.decide('测量范围：0–500',source,'技术偏离表.pdf')
        self.assertEqual(result['verdict'],'无偏离')
        self.assertEqual(result['offered_source_text'],'测量范围：0–500')
        self.assertTrue(result['evidence'][0]['offered_column'])

    def test_wrapped_thousands_value_is_not_an_item_number_between_columns(self):
        requirement='光源类型：LED光源（寿命≥100,000小时）或卤钨灯'
        source='★7 光源类型：LED光源（寿命≥\n100 ,000 小时）或卤钨灯\n★7 光源类型：LED光源（寿命≥100,000小时）或卤钨灯\n无偏离'
        records=judge.parse_explicit_deviations([self.page(source,'技术偏离表.pdf')])
        self.assertEqual(len(records),1)
        self.assertIn('100 ,000',records[0]['requirement_text'])
        self.assertEqual(records[0]['offered_text'],requirement)
        result=self.decide(requirement,source,'技术偏离表.pdf')
        self.assertEqual(result['verdict'],'无偏离')
        self.assertEqual(result['evidence'][0]['source_column'],'offered')

    def test_wrong_requirement_unit_case_cannot_apply_another_rows_positive_label(self):
        source='1 输出功率：1mW\n1 输出功率：1mW\n正偏离'
        result=self.decide('输出功率：1MW',source,'技术偏离表.pdf')
        self.assertEqual(result['verdict'],'无证据待确认')
        self.assertIsNone(result['offered_source_text'])

    def test_actual_right_column_contradiction_overrides_manufacturer_label(self):
        source='1 流量：≥100ml/min\n1 流量：80ml/min\n正偏离'
        result=self.decide('流量：≥100ml/min',source,'技术偏离表.pdf')
        self.assertEqual(result['verdict'],'负偏离')
        self.assertEqual(result['offered_source_text'],'流量：80ml/min')
        self.assertTrue(all(e.get('offered_column') for e in result['evidence']))
        unbound='1 流量：≥100ml/min\n2 流量：100ml/min\n无偏离'
        self.assertEqual(self.decide('流量：≥100ml/min',unbound,'技术偏离表.pdf')['verdict'],'无证据待确认')


if __name__=='__main__':unittest.main()

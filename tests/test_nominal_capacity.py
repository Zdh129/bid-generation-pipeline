from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from nominal_capacity import compare_nominal_capacity


class NominalCapacityTests(unittest.TestCase):
    def test_unvalidated_json_objects_do_not_create_a_capacity_judgement(self):
        for offered in [None, {}, {'approved': True, 'value': '230L'}]:
            with self.subTest(offered=offered):
                self.assertIsNone(compare_nominal_capacity('容积230-300L', offered)[0])

    def test_fixed_vessel_can_meet_either_inclusive_endpoint_or_inside_selection_band(self):
        for value in ['230L', '250L', '300L', '0.23m³', '230000mL']:
            with self.subTest(value=value):
                self.assertEqual(compare_nominal_capacity('容积230-300L', '★内容积：' + value)[0], '无偏离')

    def test_scalar_volume_outside_band_is_not_automatically_better(self):
        for value in ['229L', '301L', '0.4m³', '230mL']:
            with self.subTest(value=value):
                self.assertEqual(compare_nominal_capacity('内腔容积230L～300L', '容积' + value)[0], '负偏离')

    def test_measurement_ranges_or_unclosed_source_conditions_do_not_use_nominal_rule(self):
        pairs = [
            ('使用温度范围230-300℃', '温度230℃'),
            ('测量范围230-300L', '量程230L'),
            ('可调容积230-300L', '容积230L'),
            ('容积230-300L', '容积≥230L'),
            ('容积230-300L', '容积230-250L'),
            ('容积230-300L', '容积230L（选配）'),
            ('容积230-300L', '未提供容积230L'),
            ('容积230-300L', '典型容积230L'),
            ('容积230-300L', '容积230L温度50℃'),
            ('容积230-300L', '容积230ML'),
            ('容积300-230L', '容积230L'),
            ('容积0-300L', '容积230L'),
        ]
        for requirement, offered in pairs:
            with self.subTest(requirement=requirement, offered=offered):
                self.assertIsNone(compare_nominal_capacity(requirement, offered)[0])


if __name__ == '__main__':
    unittest.main()

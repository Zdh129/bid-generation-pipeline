from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from mass_measurement_ranges import compare_mass_measurement_range


class MassMeasurementRangesTests(unittest.TestCase):
    def test_each_end_has_its_own_unit_and_a_larger_operating_range_can_cover_request(self):
        for source in ['称量范围：0.1mg-200g', '量程0.0001g-0.2kg', '测量范围100μg—200g']:
            with self.subTest(source=source):
                self.assertEqual(compare_mass_measurement_range('量程至少覆盖：0.1g-200g', source)[0], '正偏离')

    def test_equivalent_mass_ranges_can_use_different_units_at_either_end(self):
        for source in ['称量范围100mg-0.2kg', '称量范围0.1-200g', '2、量程0.1g～200g。']:
            with self.subTest(source=source):
                self.assertEqual(compare_mass_measurement_range('量程：0.1g-200g', source)[0], '无偏离')

    def test_coverage_is_not_just_a_value_inside_a_band(self):
        for source in ['称量范围1g-200g', '称量范围0.1mg-199g', '称量范围0.1mg-200mg']:
            with self.subTest(source=source):
                self.assertEqual(compare_mass_measurement_range('量程0.1g-200g', source)[0], '负偏离')

    def test_untyped_or_qualified_records_cannot_be_interpreted_as_mass_range(self):
        for source in ['传感器（量程200g，0.1mg）', '称量范围0.1MG-200g',
                       '称量范围0.1mg-200g（典型）', '称量范围0.1mg-200g（选配）',
                       '称量范围0.1mg-200g，且具有报警功能', '未提供称量范围0.1mg-200g',
                       '温度范围0.1-200℃', '容量0.1-200L', '称量范围200g-0.1mg',
                       {'approved': True, 'range': '0.1mg-200g'}]:
            with self.subTest(source=source):
                self.assertIsNone(compare_mass_measurement_range('量程0.1g-200g', source)[0])


if __name__ == '__main__':
    unittest.main()

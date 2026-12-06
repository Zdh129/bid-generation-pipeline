"""A chosen project representation mode supplies its own consistent remarks."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from entity_sections import _profile, _field, entity_content_status


class LegalRepresentationRemarksTests(unittest.TestCase):
    def test_explicit_legal_mode_supplies_remarks_without_mutating_input(self):
        project = {'entity_profile': {'representative_mode': 'legal'}}
        original = deepcopy(project)
        self.assertEqual(_field(_profile(project), 'remarks'), '法定代表人本人参加投标。')
        self.assertNotIn('entity_profile.remarks', entity_content_status(project)['basic']['missing_fields'])
        self.assertEqual(project, original)

    def test_authorized_or_unspecified_mode_never_implies_legal_attendance(self):
        for entity in ({'representative_mode': 'authorized'}, {},
                       {'legal_representative': {'name': '测试姓名'}},
                       {'representative_mode': 'unrecognized'}):
            with self.subTest(entity=entity):
                project = {'entity_profile': entity}
                self.assertEqual(_field(_profile(project), 'remarks'), '【待确认】')
                self.assertIn('entity_profile.remarks', entity_content_status(project)['basic']['missing_fields'])

    def test_every_explicit_remarks_value_has_priority_including_pending(self):
        for explicit, expected in (
            ('按本项目实际说明。', '按本项目实际说明。'),
            ({'value': '待核说明', 'verification_status': 'needs_review', 'needs_review': True}, '【待确认】'),
            ({'value': '拒绝说明', 'verification_status': 'rejected'}, '【待确认】'),
            (None, '【待确认】'),
            ('', '【待确认】'),
        ):
            with self.subTest(explicit=explicit):
                project = {'entity_profile': {'representative_mode': 'legal', 'remarks': explicit}}
                original = deepcopy(project)
                self.assertEqual(_field(_profile(project), 'remarks'), expected)
                self.assertEqual('entity_profile.remarks' in entity_content_status(project)['basic']['missing_fields'],
                                 expected == '【待确认】')
                self.assertEqual(project, original)


if __name__ == '__main__':
    unittest.main()

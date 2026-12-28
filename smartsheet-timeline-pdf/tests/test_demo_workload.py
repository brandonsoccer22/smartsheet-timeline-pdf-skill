from datetime import date
from unittest import TestCase

from scripts.demo_workload import example
from scripts.render_workload import build_report


class PracticeWorkloadTests(TestCase):
    def test_selector_and_single_person_agree_on_peak(self):
        profile, sheets = example()
        for mode in ({'people': True}, {'only_person': 'Alex Morgan'}):
            page = build_report(profile, sheets, date(2027, 1, 1), **mode)
            self.assertIn('Feb 15, 2027 – Feb 19, 2027', page)
            self.assertIn('Up to 3 at once', page)
            self.assertIn('Equipment review', page)
            self.assertNotIn('href=', page)
            self.assertEqual('Jordan Lee' in page, 'people' in mode)
            self.assertEqual('Delivery' in page, 'people' in mode)
            self.assertIn('1 of 4 tasks without assignments', page)
            self.assertEqual('Final inspection' in page, 'people' in mode)
            self.assertEqual(page.count('<section>'), 3 if 'people' in mode else 1)

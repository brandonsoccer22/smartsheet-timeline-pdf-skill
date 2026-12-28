from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts.demo_project import practice_schedule, render_demo


ROOT = Path(__file__).resolve().parents[1]
START = date(2027, 2, 1)


class DemoTests(TestCase):
    def test_each_input_can_control_the_illustrative_finish(self):
        for index, length in enumerate((49, 21, 49)):
            starts = [START] * 3
            latest = starts[index] = START + timedelta(days=90)
            with self.subTest(index=index):
                schedule = practice_schedule(*starts)
                self.assertEqual(schedule['Installation'][0], latest + timedelta(days=length))
                self.assertEqual(schedule['Installation'][1], latest + timedelta(days=length + 13))
                end = schedule['Site layout'][1]
                self.assertEqual(schedule['Design complete'], (end, end))
                self.assertEqual(schedule['Permit review'][0], end + timedelta(days=1))
                self.assertEqual(schedule['Delivery'][0], schedule['Assembly'][1] + timedelta(days=1))

    def test_only_writes_the_requested_pdf_and_preserves_existing_files(self):
        scratch = ROOT / '.codex-private'
        scratch.mkdir(exist_ok=True)
        answers = dict(project='North Plant', owner='Example District', location='North County',
                       design=START, site=date(2027, 7, 12), assembly=date(2027, 5, 6))
        with TemporaryDirectory(dir=scratch) as folder, patch(
                'socket.socket.connect', side_effect=AssertionError('Network access')):
            output = Path(folder) / 'practice.pdf'
            with self.assertRaises(ValueError):
                render_demo(output, **dict(answers, owner=''))
            self.assertFalse(output.exists())
            self.assertEqual(render_demo(output, **answers), date(2027, 8, 15))
            pdf = output.read_bytes()
            self.assertTrue(pdf.startswith(b'%PDF-'))
            self.assertIn(b'LOCAL DEMO', pdf)
            self.assertEqual(list(Path(folder).iterdir()), [output])
            with self.assertRaises(FileExistsError):
                render_demo(output, **answers)
            self.assertEqual(output.read_bytes(), pdf)

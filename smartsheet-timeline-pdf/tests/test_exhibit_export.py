from datetime import date, datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import Workbook
from PIL import Image

from scripts.exhibit_from_export import export_summary, render_export


ROOT = Path(__file__).resolve().parents[1]
LAYOUT = ROOT / 'templates/exhibit-layout.json'
AS_OF = date(2027, 1, 4)


class ExportTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / '.codex-private'
        scratch.mkdir(exist_ok=True)
        temp = TemporaryDirectory(dir=scratch)
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.file = folder / 'North Plant.xlsx'
        self.project = folder / 'project.json'
        self.output = folder / 'interim.pdf'
        self.layout = json.loads(LAYOUT.read_text())
        self.job = json.loads((ROOT / 'templates/exhibit-project.json').read_text())
        self.job.update(sheet_id=None, export_stem=self.file.stem, logo='mark.png')
        Image.new('RGB', (24, 8), 'blue').save(folder / 'mark.png')
        self.book = Workbook()
        self.book.active.title = 'Summary'
        self.sheet = self.book.create_sheet('Schedule')
        self.sheet.append(['Finish', 'Task Name', 'Duration', 'Start'])
        for n, row in enumerate(self.layout['rows']):
            name = row.get('name', 'North Plant')
            if 'section' not in row:
                self.sheet.append([None, name])
                continue
            start = AS_OF + timedelta(days=30 * n)
            finish = start + timedelta(days=0 if row.get('milestone') else 10)
            self.sheet.append([finish.isoformat(), name, '', datetime.combine(start, datetime.min.time())])

    def render(self):
        self.project.write_text(json.dumps(self.job))
        self.book.save(self.file)
        render_export(self.file, LAYOUT, self.project, self.output, AS_OF)

    def test_export_dates_logo_and_no_new_binding_on_disk(self):
        self.render()
        summary = export_summary(self.file, self.layout, self.job)
        self.assertEqual([c['value'] for c in summary['rows'][2]['cells']],
                         ['Site layout', '2027-03-05', '2027-03-15'])
        self.assertTrue(self.output.read_bytes().startswith(b'%PDF-'))
        self.assertEqual(json.loads(self.project.read_text()), self.job)
        self.assertEqual(list(self.file.parent.glob('*.json')), [self.project])
        with self.assertRaises(FileExistsError):
            self.render()

    def test_requires_explicit_filename_and_checks_first_task(self):
        self.book.save(self.file)
        for patch in ({'sheet_id': 1001}, {'export_stem': 'South Plant'}, {'export_stem': None},
                      {'export_heading': 'Wrong project'}, {'project': 'SOUTH PLANT'}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                export_summary(self.file, self.layout, {**self.job, **patch})
            self.assertFalse(self.output.exists())
        self.sheet['B2'] = 'First row heading'
        self.job['export_heading'] = 'First row heading'
        self.render()
        self.assertTrue(self.output.exists())

    def test_rejects_ambiguous_or_partial_schedule(self):
        self.book.copy_worksheet(self.sheet)
        with self.assertRaisesRegex(ValueError, 'exactly one worksheet'):
            self.render()
        del self.book[self.book.sheetnames[-1]]
        self.sheet['C1'] = 'Start'
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.render()
        self.sheet['C1'] = 'Duration'
        self.sheet.append([None, 'Unmapped activity'])
        with self.assertRaisesRegex(ValueError, 'Unexpected data'):
            self.render()
        self.sheet.delete_rows(self.sheet.max_row - 1, 2)
        with self.assertRaisesRegex(ValueError, 'every sheet row'):
            self.render()
        self.assertFalse(self.output.exists())

    def test_rejects_renamed_activities_and_unreliable_dates(self):
        for address, value in [('B4', 'Other task'), ('A4', '=D4+10'), ('A4', '03/05/27'),
                               ('A4', None), ('A4', '2027-03-01')]:
            cell = self.sheet[address]
            old = cell.value
            cell.value = value
            with self.subTest(address=address, value=value), self.assertRaises(ValueError):
                self.render()
            cell.value = old
            self.assertFalse(self.output.exists())

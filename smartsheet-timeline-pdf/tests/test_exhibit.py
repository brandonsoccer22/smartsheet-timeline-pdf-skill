from copy import deepcopy
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.bind_exhibit import bind
from scripts.render_exhibit import calendar, pack, render_exhibit, sections_for


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'templates/exhibit-project.json'
AS_OF = date(2026, 12, 27)


class ExhibitTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / '.codex-private'
        scratch.mkdir(exist_ok=True)
        temp = TemporaryDirectory(dir=scratch)
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name) / 'schedule.pdf'
        layout = json.loads((ROOT / 'templates/exhibit-layout.json').read_text())
        rows = []
        for n, entry in enumerate(layout['rows'], 1):
            start = AS_OF + timedelta(days=35 * n)
            finish = start if entry.get('milestone') else start + timedelta(days=28)
            cells = [entry.get('name', 'North Plant'), start.isoformat(), finish.isoformat()]
            rows.append({'rowNumber': n, 'rowId': 100 + n, 'cells': [
                {'columnIndex': i, 'value': value} for i, value in enumerate(cells)]})
        self.sheet = {
            'sheetId': 1001, 'rows': rows,
            'metadata': {'isSampled': False, 'filtersApplied': 'None', 'rowsInSheet': len(rows)},
            'availableColumns': [{'index': i, 'title': title}
                                 for i, title in enumerate(['Task Name', 'Start', 'Finish'])],
        }
        self.profile = bind(self.sheet, layout, 1001)

    def test_render_and_preserve_existing_file(self):
        render_exhibit(self.sheet, self.profile, PROJECT, self.output, AS_OF)
        original = self.output.read_bytes()
        self.assertTrue(original.startswith(b'%PDF-'))
        self.assertTrue(original.rstrip().endswith(b'%%EOF'))
        with self.assertRaises(FileExistsError):
            render_exhibit(self.sheet, self.profile, PROJECT, self.output, AS_OF)
        self.assertEqual(self.output.read_bytes(), original)

    def test_reject_unreliable_refresh_before_writing(self):
        for case in ('sheet', 'sampled', 'wrong_id', 'moved', 'renamed', 'long_milestone'):
            sheet = deepcopy(self.sheet)
            rows = sheet['rows']
            if case == 'sheet':
                sheet['sheetId'] = 43
            elif case == 'sampled':
                sheet['metadata']['isSampled'] = True
            elif case == 'wrong_id':
                rows[2]['rowId'] = 999
            elif case == 'moved':
                rows[2], rows[3] = rows[3], rows[2]
                rows[2]['rowNumber'], rows[3]['rowNumber'] = 3, 4
            elif case == 'renamed':
                rows[2]['cells'][0]['value'] = 'Revised task'
            else:
                milestone = next(r for r, e in zip(rows, self.profile['rows']) if e.get('milestone'))
                start = date.fromisoformat(milestone['cells'][1]['value'])
                milestone['cells'][2]['value'] = (start + timedelta(days=1)).isoformat()
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    render_exhibit(sheet, self.profile, PROJECT, self.output, AS_OF)
                self.assertFalse(self.output.exists())

    def test_reuse_does_not_carry_forward_the_previous_title_block(self):
        job = json.loads(PROJECT.read_text())
        path = self.output.with_suffix('.json')
        del job['sheet_id']
        for fields in ({}, {'sheet_id': 99}, {'sheet_id': None}, {'sheet_id': 1001.0}):
            with self.subTest(fields=fields):
                path.write_text(json.dumps({**job, **fields}))
                with self.assertRaisesRegex(ValueError, 'title block'):
                    render_exhibit(self.sheet, self.profile, path, self.output, AS_OF)
                self.assertFalse(self.output.exists())

    def test_refresh_dates_move_bars_without_renumbering_or_dropping_tasks(self):
        self.sheet['rows'][2]['cells'][1]['value'] = '2026-12-28'
        self.sheet['rows'].reverse()
        groups = sections_for(self.sheet, self.profile)
        self.assertEqual([len(g) for g in groups], [2, 2, 1, 1, 2])
        self.assertEqual(groups[0][0][:2], ('Site layout', date(2026, 12, 28)))
        ticks, x = calendar(groups)
        self.assertEqual(ticks[0], date(2026, 10, 1))
        self.assertEqual(ticks[-1].month % 3, 1)
        self.assertGreater(x(date(2027, 1, 1)), x(date(2026, 12, 31)))

    def test_short_bars_and_milestones_keep_their_numbers_on_page(self):
        end = date(2028, 3, 31)
        tasks = [('One day', end, end, False), ('Approval', end, end, True)]
        _, x = calendar([tasks, [('Long', date(2027, 1, 1), end, False)]])
        count, positions = pack(tasks, x)
        self.assertEqual(count, 2)
        self.assertEqual({bar[-2] for bar in positions}, {'1', '2'})
        for _, a, b, _, center, _, inside in positions:
            self.assertFalse(inside)
            self.assertLess(center, a)
            self.assertLessEqual(b, 1194)

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts.bind_exhibit import bind


class BindExhibitTests(unittest.TestCase):
    def setUp(self):
        self.layout = {
            'columns': {'name': 'Task', 'start': 'Start', 'finish': 'Finish'},
            'sections': ['Engineering'],
            'rows': [
                {'project_heading': True},
                {'name': 'Engineering'},
                {'name': 'Design', 'section': 0, 'label': 'Plans', 'milestone': True},
            ],
        }
        self.sheet = {
            'sheetId': 99, 'sheetName': 'Private schedule',
            'metadata': {'isSampled': False, 'filtersApplied': 'None', 'rowsInSheet': 3},
            'availableColumns': [{'title': 'Task', 'index': 2}],
            'rows': [
                {'rowNumber': i, 'rowId': 100 + i, 'cells': [{'columnIndex': 2, 'value': title}]}
                for i, title in [(3, 'Design'), (1, 'New project'), (2, 'Engineering')]
            ],
        }

    def test_binds_in_sheet_order_with_fresh_ids_and_no_sheet_metadata(self):
        original = deepcopy(self.layout)
        result = bind(self.sheet, self.layout, 99)
        self.assertEqual(self.layout, original)
        self.assertEqual(result, {**original, 'sheet_id': 99, 'rows': [
            {'project_heading': True, 'name': 'New project', 'id': 101},
            {'name': 'Engineering', 'id': 102},
            {**original['rows'][2], 'id': 103},
        ]})

    def test_checks_exact_row_positions_even_with_duplicate_task_names(self):
        self.layout['rows'][0] = {'name': 'New project'}
        self.layout['rows'][1]['name'] = 'Design'
        self.sheet['rows'][2]['cells'][0]['value'] = 'Design'
        self.assertEqual(bind(self.sheet, self.layout, 99)['rows'][2]['id'], 103)
        self.sheet['rows'][1]['cells'][0]['value'] = 'Renamed'
        with self.assertRaisesRegex(ValueError, 'Row 1'):
            bind(self.sheet, self.layout, 99)

    def test_refuses_partial_snapshots_and_wrong_sheet(self):
        with self.assertRaises(ValueError):
            bind(self.sheet, self.layout, 1)
        for key, value in [('isSampled', True), ('filtersApplied', 'Active'),
                           ('rowsInSheet', 4), ('rowsActual', 2), ('rowsInFilter', 2)]:
            sheet = deepcopy(self.sheet)
            sheet['metadata'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                bind(sheet, self.layout, 99)

    def test_refuses_moved_missing_or_duplicate_rows_and_bad_ids(self):
        for case in ('moved', 'missing', 'duplicate', 'gap', 'same_id', 'bad_id', 'blank'):
            sheet = deepcopy(self.sheet)
            rows = sheet['rows']
            if case == 'moved':
                rows[0]['rowNumber'], rows[2]['rowNumber'] = 2, 3
            elif case == 'missing':
                rows.pop()
            elif case == 'duplicate':
                rows[0]['rowNumber'] = 2
            elif case == 'gap':
                rows[0]['rowNumber'] = 4
            elif case == 'same_id':
                rows[0]['rowId'] = rows[1]['rowId']
            elif case == 'bad_id':
                rows[0]['rowId'] = '103'
            else:
                rows[1]['cells'] = []
            with self.subTest(case=case), self.assertRaises(ValueError):
                bind(sheet, self.layout, 99)

    def test_rejects_existing_bindings_and_heading_wildcards(self):
        for extra in ({'sheet_id': 99}, {'title': 'Old title'}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                bind(self.sheet, {**self.layout, **extra}, 99)
        for field in ({'id': 101}, {'project_heading': True}):
            layout = deepcopy(self.layout)
            layout['rows'][1].update(field)
            with self.subTest(field=field), self.assertRaises(ValueError):
                bind(self.sheet, layout, 99)

    def test_cli_never_overwrites_an_existing_profile(self):
        root = Path(__file__).resolve().parents[1]
        scratch = root / '.codex-private'
        scratch.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=scratch) as tmp:
            summary, layout, profile = [Path(tmp) / f'{name}.json' for name in ('sheet', 'layout', 'profile')]
            summary.write_text(json.dumps(self.sheet))
            layout.write_text(json.dumps(self.layout))
            command = [sys.executable, '-B', root / 'scripts/bind_exhibit.py',
                       summary, layout, profile, '--sheet-id', '99']
            subprocess.run(command, check=True)
            self.assertEqual(json.loads(profile.read_text()), bind(self.sheet, self.layout, 99))
            profile.write_text('Saved profile')
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertEqual(profile.read_text(), 'Saved profile')

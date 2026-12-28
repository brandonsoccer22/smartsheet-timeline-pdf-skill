from contextlib import redirect_stdout
from datetime import date, timedelta
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import exhibit_from_api as api
from scripts import settings as cfg
from scripts.render_exhibit import read


class ApiExhibitTests(TestCase):
    def setUp(self):
        scratch = cfg.ROOT / '.codex-private'
        scratch.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.job = self.base / 'plant.json'
        self.job.write_bytes((cfg.ROOT / 'templates/exhibit-project.json').read_bytes())
        self.profile = self.base / 'plant-rows.json'
        self.pdf = self.base / 'reports/plant.pdf'
        self.settings = {
            cfg.TOKEN: 'dummy-no-real-token', cfg.TEMPLATE: '1234',
            'EXHIBIT_PROJECT': str(self.job), 'EXHIBIT_LAYOUT': 'templates/exhibit-layout.json',
            'EXHIBIT_COLORS': 'templates/exhibit-colors.json',
        }
        layout = read(cfg.ROOT / self.settings['EXHIBIT_LAYOUT'])
        rows = []
        for n, entry in enumerate(layout['rows'], 1):
            start = date(2027, 1, 1) + timedelta(days=20*n)
            end = start if entry.get('milestone') else start+timedelta(days=14)
            values = [entry.get('name', 'North Plant'), start.isoformat(), end.isoformat()]
            rows.append({'rowId': 100+n, 'rowNumber': n, 'cells': [
                {'columnIndex': k, 'value': v} for k, v in enumerate(values)]})
        self.summary = {
            'sheetId': 1001, 'version': 2, 'source': {'type': 'template', 'id': 1234},
            'metadata': {'isSampled': False, 'filtersApplied': None, 'rowsInSheet': len(rows)},
            'availableColumns': [{'title': t, 'index': i} for i, t in
                                 enumerate(('Task Name', 'Start', 'Finish'))], 'rows': rows,
        }
        fetch = patch.object(api, 'fetch_summary', return_value=self.summary)
        self.fetch = fetch.start()
        self.addCleanup(fetch.stop)

    def command(self, *args, error=None):
        with patch.object(cfg, 'settings', return_value=self.settings), \
                patch.object(sys, 'argv', ['exhibit_from_api.py', *map(str, args)]), \
                patch.object(sys, 'stderr', new_callable=StringIO) as err, redirect_stdout(StringIO()) as out:
            if error:
                with self.assertRaises(SystemExit):
                    api.main()
                self.assertIn(error, err.getvalue())
            else:
                api.main()
                self.assertIn('version 2', out.getvalue())
            self.assertNotIn('dummy-no-real-token', err.getvalue()+out.getvalue())

    def test_pins_rows_once_and_refreshes_without_excel(self):
        self.command('bind')
        pinned = self.profile.read_bytes()
        self.command('bind', error='fresh output')
        self.command('render', self.pdf)
        self.assertTrue(self.pdf.read_bytes().startswith(b'%PDF-'))
        self.command('render', self.pdf, error='fresh output')
        self.assertEqual(self.fetch.call_count, 2)
        self.summary['rows'][1]['rowId'] = 8765
        second = self.base / 'changed.pdf'
        self.command('render', second, error='Sheet rows changed')
        self.assertFalse(second.exists())
        self.assertEqual(self.profile.read_bytes(), pinned)

    def test_template_source_check_and_existing_job_exception(self):
        for source in ({}, {'type': 'sheet', 'id': 1234}, {'type': 'template', 'id': 4321}):
            self.summary['source'] = source
            self.command('bind', error='source does not match')
            self.assertFalse(self.profile.exists())
        self.command('bind', '--existing-sheet')
        self.settings['EXHIBIT_PROJECT'] = ''
        self.command('render', self.pdf, '--project', self.job)
        self.assertTrue(self.pdf.is_file())

    def test_snapshot_is_usable_for_other_renderers(self):
        destination = self.base / 'summary.json'
        self.command('snapshot', '--sheet-id', 1001, destination)
        self.assertEqual(read(destination), self.summary)
        self.assertNotIn(self.settings[cfg.TOKEN], destination.read_text())
        self.assertIsNone(self.fetch.call_args.kwargs['assignee_column'])

    def test_snapshot_assignment_column_is_only_requested_explicitly(self):
        destination = self.base / 'people.json'
        self.command('snapshot', '--sheet-id', 1001, '--assignee-column', 'Task owner', destination)
        self.assertEqual(self.fetch.call_args.kwargs['assignee_column'], 'Task owner')
        self.assertEqual(read(destination), self.summary)

    def test_rejects_wrong_assets_and_missing_token_before_network(self):
        self.command('snapshot', '--sheet-id', 1234, self.pdf, error='saved sheet')
        self.command('render', self.pdf, error='bind command')
        self.profile.write_text(json.dumps({'sheet_id': 1002}))
        self.command('render', self.pdf, error='different project')
        self.settings[cfg.TOKEN] = ''
        self.command('bind', error='setup.py')
        self.fetch.assert_not_called()

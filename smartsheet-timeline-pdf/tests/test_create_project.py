from contextlib import redirect_stdout
from copy import deepcopy
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import create_project as app
from scripts import settings as cfg
from scripts.render_exhibit import read


def example_sheet(name):
    layout = read(cfg.ROOT / 'templates/exhibit-layout.json')
    columns = [
        ('Task Name', 'TEXT_NUMBER', None), ('Duration', 'DURATION', 'GANTT_DURATION'),
        ('Start', 'ABSTRACT_DATETIME', 'GANTT_START_DATE'), ('Finish', 'ABSTRACT_DATETIME', 'GANTT_END_DATE'),
        ('Predecessors', 'PREDECESSOR', 'GANTT_PREDECESSOR')]
    rows = []
    for n, entry in enumerate(layout['rows'], 1):
        values = [entry.get('name', 'Sample heading'), '0' if entry.get('milestone') else '1d',
                  '2027-01-04T08:00:00', '2027-01-04T08:00:00', None]
        row = {'id': 100+n, 'rowNumber': n,
               'cells': [{'columnId': i+10, 'value': v} for i, v in enumerate(values)]}
        if n > 1:
            row['parentId'] = 101 if 'section' not in entry else 100+heading
        if 'section' not in entry:
            heading = n
        elif n not in (3, 6, 13):
            pred = {4: 3, 7: 6, 14: 13}.get(n, 4)
            link = {'rowId': 100+pred, 'rowNumber': pred, 'type': 'FS'}
            row['cells'][4].update(value=str(pred), objectValue={'predecessors': [link]})
        rows.append(row)
    return {'id': 33, 'source': {'type': 'template', 'id': 22}, 'workspace': {'id': 1000},
            'name': name, 'accessLevel': 'OWNER', 'dependenciesEnabled': True, 'version': 0,
            'totalRowCount': len(rows), 'rows': rows,
            'columns': [{'id': i+10, 'index': i, 'title': title, 'type': kind, 'tags': [tag], 'primary': i == 0}
                        for i, (title, kind, tag) in enumerate(columns)]}


class CreateTests(TestCase):
    def setUp(self):
        scratch = cfg.ROOT / '.codex-private'
        scratch.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.pdf = self.folder / 'test.pdf'
        self.req = self.folder / 'request.json'
        self.request = read(cfg.ROOT / 'templates/new-project.json')
        self.sheet = example_sheet(self.request['name'])
        self.access = [{'type': 'USER', 'userId': '123', 'accessLevel': 'OWNER'}]
        self.sheet_access = self.access*2
        self.items = []
        self.publish = {'readOnlyLiteEnabled': False, 'readOnlyFullEnabled': False,
                        'readWriteEnabled': False, 'icalEnabled': False}
        self.rules = {'totalCount': 0, 'data': []}
        self.version = None
        self.saved = deepcopy(self.sheet)
        self.saved['version'] = 2
        self.saved['rows'][0]['cells'][0]['value'] = self.request['name']
        self.saved['rows'][0]['cells'][1]['value'] = '200d'
        self.saved['rows'][3]['cells'][4]['objectValue']['predecessors'][0]['inCriticalPath'] = True
        for change in self.request['starts']:
            for column in (2, 3):
                self.saved['rows'][change['row']-1]['cells'][column]['value'] = change['date']
        settings = {cfg.TOKEN: 'fixture', cfg.TEMPLATE: '22', cfg.PARENT: 'workspace:1000',
                    'EXHIBIT_LAYOUT': 'templates/exhibit-layout.json',
                    'EXHIBIT_COLORS': 'templates/exhibit-colors.json'}
        for name, mock in [('config', patch.object(cfg, 'settings', return_value=settings)),
                           ('template_get', patch('scripts.setup.get_json', side_effect=self.response)),
                           ('get', patch.object(app.api, 'get_json', side_effect=self.response)),
                           ('post', patch.object(app.api, 'create_from_template', return_value=33)),
                           ('put', patch.object(app.api, 'write_initial_rows'))]:
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def response(self, token, path):
        current = self.saved if self.put.called else self.sheet
        if path.startswith('/workspaces/1000/children?'):
            return {'data': self.items + [{'resourceType': 'template', 'id': 22, 'name': 'Example'}]}
        if path == '/workspaces/1000/metadata':
            return {'id': 1000, 'name': 'Private schedules', 'accessLevel': 'OWNER'}
        if path == '/shares?assetType=workspace&assetId=1000':
            return {'items': self.access}
        if path == '/shares?assetType=sheet&assetId=33&sharingInclude=WORKSPACE':
            return {'items': self.sheet_access}
        if path == '/sheets/33/publish':
            return self.publish
        if path == '/sheets/33/automationrules?includeAll=true':
            return self.rules
        if path == '/sheets/33/version':
            return {'version': self.version if self.version is not None else current['version']}
        if path.startswith('/sheets/33?include=source,objectValue'):
            return current
        self.fail('Unexpected route ' + path)

    def run_job(self, apply=True):
        if not self.req.exists():
            app.save_json(self.req, self.request)
        with redirect_stdout(StringIO()):
            return app.create(self.req, self.pdf, apply)

    def test_preview_cannot_write(self):
        self.run_job(False)
        self.post.assert_not_called()
        self.put.assert_not_called()
        self.assertEqual(list(self.folder.iterdir()), [self.req])

    @patch('reportlab.rl_config.invariant', True)  # Freeze PDF timestamps and document IDs.
    def test_assigned_to_preserves_dependencies_and_printed_exhibit(self):
        layout = read(cfg.ROOT / 'templates/exhibit-layout.json')
        starts = app.inputs(self.request, layout)
        project = self.folder / 'project.json'
        app.save_json(project, dict(self.request['project'], sheet_id=33))

        def inspect_and_render(sheet, filename):
            inspection = app.inspect_schedule(sheet, layout, 33, 22, 1000, self.request['name'], starts)
            self.get.side_effect = [sheet, {'version': sheet['version']}]
            summary = app.api.fetch_summary('fixture', 33, layout['columns'])
            output = self.folder / filename
            app.render_exhibit(summary, inspection[1], project, output, date(2027, 1, 1))
            return inspection, summary, output.read_bytes()

        baseline = inspect_and_render(self.saved, 'baseline.pdf')
        self.assertTrue(baseline[2].startswith(b'%PDF-'))
        contact = {'objectType': 'CONTACT', 'name': 'Alex Morgan'}
        for kind, value in [('CONTACT_LIST', contact),
                            ('MULTI_CONTACT_LIST', {'objectType': 'MULTI_CONTACT', 'values': [contact]})]:
            with self.subTest(kind=kind):
                sheet = deepcopy(self.saved)
                sheet['columns'].append({'id': 15, 'index': 5, 'title': 'Assigned To', 'type': kind})
                sheet['rows'][3]['cells'].append({'columnId': 15, 'value': contact['name'],
                                                 'objectValue': value})
                self.assertEqual(inspect_and_render(sheet, kind + '.pdf'), baseline)

    def test_creation_rebinds_and_accepts_recalculated_critical_path(self):
        self.assertEqual(self.run_job(), 33)
        self.post.assert_called_once_with('fixture', 1000, 22, self.request['name'])
        self.put.assert_called_once_with('fixture', 33, [
            {'id': 101, 'cells': [{'columnId': 10, 'value': self.request['name']}]},
            {'id': 103, 'cells': [{'columnId': 12, 'value': '2027-02-01'}]},
            {'id': 106, 'cells': [{'columnId': 12, 'value': '2027-07-12'}]},
            {'id': 113, 'cells': [{'columnId': 12, 'value': '2027-05-06'}]}])
        self.assertEqual(read(self.folder / 'project-rows.json')['sheet_id'], 33)
        self.assertEqual(read(self.folder / 'before.json'), self.sheet)
        self.assertEqual(read(self.folder / 'after.json'), self.saved)
        self.assertTrue(self.pdf.read_bytes().startswith(b'%PDF-'))
        with self.assertRaisesRegex(ValueError, 'fresh'):
            self.run_job()
        self.post.assert_called_once()

    def test_duplicate_and_shared_destination_refused_before_creation(self):
        self.items.append({'name': self.request['name'].swapcase(), 'id': 11, 'resourceType': 'sheet'})
        with self.assertRaisesRegex(ValueError, 'already'):
            self.run_job()
        self.items.clear()
        self.access.append({'type': 'GROUP', 'accessLevel': 'VIEWER'})
        with self.assertRaisesRegex(ValueError, 'private'):
            self.run_job()
        self.post.assert_not_called()

    def test_uncertain_post_is_not_retried(self):
        self.post.side_effect = ValueError('Timeout')
        with self.assertRaisesRegex(ValueError, 'Timeout'):
            self.run_job()
        with self.assertRaisesRegex(ValueError, 'fresh'):
            self.run_job()
        self.post.assert_called_once()
        self.put.assert_not_called()

    def test_wrong_task_name_rejected_before_network(self):
        self.request['starts'][0]['task'] = 'Old name'
        with self.assertRaisesRegex(ValueError, 'exact task'):
            self.run_job()
        self.get.assert_not_called()

    def test_pdf_title_block_is_checked_before_creating_a_sheet(self):
        self.request['project']['owner'] = 'Very long owner name ' * 6
        with self.assertRaisesRegex(ValueError, 'shorter owner'):
            self.run_job()
        self.get.assert_not_called()
        self.post.assert_not_called()

    def test_new_sheet_must_be_private_unpublished_and_without_rules(self):
        self.sheet_access.append({'type': 'USER', 'userId': '567', 'accessLevel': 'VIEWER'})
        with self.assertRaisesRegex(ValueError, 'private'):
            self.run_job()
        self.sheet_access.pop()
        self.publish['readOnlyFullEnabled'] = True
        with self.assertRaisesRegex(ValueError, 'publishing'):
            app.check_private('fixture', 33, 1000, 123)
        self.publish['readOnlyFullEnabled'] = False
        self.rules['totalCount'] = 1
        with self.assertRaisesRegex(ValueError, 'automation'):
            app.check_private('fixture', 33, 1000, 123)
        self.put.assert_not_called()

    def test_wrong_origin_stops_before_updates(self):
        self.sheet['source']['id'] = 91
        with self.assertRaisesRegex(ValueError, 'origin'):
            self.run_job()
        self.put.assert_not_called()

    def test_dependent_start_stops_before_updates(self):
        self.request['starts'][0].update(row=4, task='Design complete')
        with self.assertRaisesRegex(ValueError, 'independent'):
            self.run_job()
        self.put.assert_not_called()

    def test_changed_version_prevents_updates(self):
        self.version = 5
        with self.assertRaisesRegex(ValueError, 'changed during'):
            self.run_job()
        self.put.assert_not_called()

    def test_no_sample_start_can_be_omitted(self):
        self.request['starts'].pop()
        with self.assertRaisesRegex(ValueError, 'every independent'):
            self.run_job()
        self.put.assert_not_called()

    def test_never_overwrite_a_calculated_start(self):
        self.sheet['rows'][2]['cells'][2]['formula'] = '=TODAY()'
        with self.assertRaisesRegex(ValueError, 'formula'):
            self.run_job()
        self.put.assert_not_called()

    def test_lag_change_blocks_pdf(self):
        self.saved['rows'][3]['cells'][4]['objectValue']['predecessors'][0]['lag'] = {'days': 1}
        with self.assertRaisesRegex(ValueError, 'dependencies'):
            self.run_job()
        self.assertFalse(self.pdf.exists())
        self.put.assert_called_once()

    def test_calendar_adjustment_blocks_pdf(self):
        self.saved['rows'][2]['cells'][2]['value'] = '2027-02-02'
        with self.assertRaisesRegex(ValueError, 'calendar'):
            self.run_job()
        self.assertFalse(self.pdf.exists())

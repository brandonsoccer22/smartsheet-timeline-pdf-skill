from copy import deepcopy
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts.bind_exhibit import bind
from scripts.smartsheet_api import create_from_template, fetch_summary, get_json, write_initial_rows


TOKEN = 'synthetic-only'
COLUMNS = {'name': 'Activity', 'start': 'Begins', 'finish': 'Ends'}


class SmartsheetApiTests(TestCase):
    def setUp(self):
        connection = patch('scripts.smartsheet_api.HTTPSConnection')
        self.https = connection.start()
        self.addCleanup(connection.stop)
        self.client = self.https.return_value
        self.sheet = {
            'id': 876, 'version': 0, 'name': 'North', 'totalRowCount': 2,
            'source': {'type': 'Template', 'id': 8765},
            'columns': [
                {'id': 22, 'index': 1, 'title': 'Private', 'type': 'TEXT_NUMBER'},
                {'id': 23, 'index': 2, 'title': 'Begins', 'type': 'ABSTRACT_DATETIME',
                 'tags': ['GANTT_START_DATE']},
                {'id': 24, 'index': 3, 'title': 'Ends', 'type': 'DATE'},
                {'id': 21, 'index': 0, 'title': 'Activity', 'type': 'TEXT_NUMBER'},
            ],
            'rows': [
                {'id': 123, 'rowNumber': 1, 'cells': [{'columnId': 21, 'value': 'North'}]},
                {'id': 124, 'rowNumber': 2, 'parentId': 123, 'cells': [
                    {'columnId': 24, 'value': '2028-03-04'},
                    {'columnId': 21, 'value': 'Task '},
                    {'columnId': 22, 'value': 'sensitive'},
                    {'columnId': 23, 'value': '2028-02-29T08:00:00Z', 'displayValue': '2/29/28'},
                ]},
            ],
        }

    def respond(self, *bodies):
        self.client.getresponse.side_effect = [
            Mock(status=200, **{'read.return_value': json.dumps(body).encode()}) for body in bodies]

    def test_paginated_schedule_binds_with_live_ids_and_only_mapped_values(self):
        self.respond(*[{**self.sheet, 'rows': [r]} for r in self.sheet['rows']], {'version': 0})
        summary = fetch_summary(TOKEN, 876, COLUMNS)
        self.assertEqual(summary['source'], {'type': 'template', 'id': 8765})
        self.assertEqual(summary['version'], 0)
        self.assertEqual(summary['rows'][1]['parentId'], 123)
        self.assertEqual(summary['rows'][1]['cells'], [
            {'columnIndex': 0, 'value': 'Task '},
            {'columnIndex': 2, 'value': '2028-02-29T08:00:00Z'},
            {'columnIndex': 3, 'value': '2028-03-04'},
        ])
        self.assertNotIn('sensitive', str(summary))
        self.assertNotIn(TOKEN, str(summary))
        layout = {'columns': COLUMNS, 'sections': ['Work'],
                  'rows': [{'project_heading': True}, {'name': 'Task ', 'section': 0}]}
        self.assertEqual(bind(summary, layout, 876)['rows'][1]['id'], 124)
        calls = self.client.request.call_args_list
        self.assertEqual(len(calls), 3)
        for call in calls:
            self.assertEqual(call.args[0], 'GET')
            self.assertEqual(call.kwargs['headers']['Authorization'], 'Bearer ' + TOKEN)
        for n, call in enumerate(calls[:2], 1):
            self.assertTrue(call.args[1].startswith('/2.0/sheets/876?include=source&'))
            self.assertIn(f'&page={n}', call.args[1])
        self.assertEqual(calls[2].args[1], '/2.0/sheets/876/version')

    def test_missing_source_and_changed_version(self):
        del self.sheet['source']
        self.respond(self.sheet, {'version': 0})
        self.assertEqual(fetch_summary(TOKEN, 876, COLUMNS)['source'], {})
        self.respond(self.sheet, {'version': 1})
        with self.assertRaisesRegex(ValueError, 'changed'):
            fetch_summary(TOKEN, 876, COLUMNS)

    def assigned_sheet(self, kind, **cell):
        sheet = deepcopy(self.sheet)
        sheet['columns'].append({'id': 25, 'index': 4, 'title': 'Assigned To', 'type': kind})
        sheet['rows'][1]['cells'].append(dict(cell, columnId=25))
        return sheet

    def test_assignments_are_opt_in_and_preserve_only_selected_identity_fields(self):
        email = 'team' + '@' + 'example.invalid'
        contacts = [{'objectType': 'CONTACT', 'email': email, 'name': 'Example Team',
                     'userId': 'private-id', 'imageId': 'private-image'},
                    {'objectType': 'CONTACT', 'name': 'Other Team'}]
        sheet = self.assigned_sheet('MULTI_CONTACT_LIST', value='Example Team, Other Team',
                                    objectValue={'objectType': 'MULTI_CONTACT', 'values': contacts})
        self.respond(sheet, {'version': 0})
        default = fetch_summary(TOKEN, 876, COLUMNS)
        self.assertNotIn(email, str(default))
        self.assertNotIn('Example Team', str(default))
        self.assertNotIn('objectValue', self.client.request.call_args_list[0].args[1])
        self.respond(*[{**sheet, 'rows': [r]} for r in sheet['rows']], {'version': 0})
        summary = fetch_summary(TOKEN, 876, COLUMNS, assignee_column='Assigned To')
        for call in self.client.request.call_args_list[-3:-1]:
            self.assertIn('include=source,objectValue&level=2', call.args[1])
            self.assertEqual(call.args[0], 'GET')
        self.assertEqual(summary['metadata']['columnsSelected'], 'Activity, Begins, Ends, Assigned To')
        self.assertEqual(summary['rows'][0]['cells'][3], {'columnIndex': 4, 'value': None})
        self.assertEqual(summary['rows'][1]['cells'][3]['value'],
                         [{'name': 'Example Team', 'email': email}, {'name': 'Other Team'}])
        for row, original in zip(summary['rows'], default['rows']):
            self.assertEqual({**row, 'cells': row['cells'][:3]}, original)
        for omitted in ('private-id', 'private-image', 'sensitive', TOKEN):
            self.assertNotIn(omitted, str(summary))

    def test_single_contacts_and_text_assignments(self):
        email = 'person' + '@' + 'example.invalid'
        for kind, cell, expected in (
                ('CONTACT_LIST', {'value': email, 'displayValue': 'A B'}, [{'name': 'A B', 'email': email}]),
                ('CONTACT_LIST', {'objectValue': {'objectType': 'CONTACT', 'email': email},
                                  'displayValue': 'A B'}, [{'name': 'A B', 'email': email}]),
                ('CONTACT_LIST', {'objectValue': {'objectType': 'CONTACT', 'name': 'A B'},
                                  'value': email}, [{'name': 'A B', 'email': email}]),
                ('CONTACT_LIST', {'value': 'A B'}, 'A B'),
                ('TEXT_NUMBER', {'value': ' A B '}, 'A B'),
                ('TEXT_NUMBER', {'value': ' '}, None)):
            with self.subTest(kind=kind, cell=cell):
                self.respond(self.assigned_sheet(kind, **cell), {'version': 0})
                summary = fetch_summary(TOKEN, 876, COLUMNS, assignee_column='Assigned To')
                self.assertEqual(summary['rows'][1]['cells'][3]['value'], expected)

    def test_requires_exact_assignment_column_and_complete_contact_data(self):
        for title in (' ', 'Activity', 'Ends'):
            with self.assertRaises(ValueError):
                fetch_summary(TOKEN, 876, COLUMNS, assignee_column=title)
        self.https.assert_not_called()
        duplicate = self.assigned_sheet('CONTACT_LIST')
        duplicate['columns'].append(dict(duplicate['columns'][-1], id=26, index=5))
        for sheet in (self.sheet, duplicate, self.assigned_sheet('CHECKBOX'),
                      self.assigned_sheet('MULTI_CONTACT_LIST', value='A, B'),
                      self.assigned_sheet('MULTI_CONTACT_LIST', objectValue={
                          'objectType': 'MULTI_CONTACT', 'values': [{'name': 'A'}, {'userId': 'X'}]})):
            self.respond(sheet, {'version': 0})
            with self.assertRaises(ValueError):
                fetch_summary(TOKEN, 876, COLUMNS, assignee_column='Assigned To')

    def test_rejects_changed_incomplete_or_repeated_pages(self):
        first, last = [{**self.sheet, 'rows': [r]} for r in self.sheet['rows']]
        for change in ({'rows': []}, {'rows': first['rows']}, {'version': 1}, {'id': 877},
                       {'totalRowCount': 3}, {'columns': self.sheet['columns'][:-1]}):
            self.respond(first, {**last, **change})
            with self.subTest(change=change), self.assertRaises(ValueError):
                fetch_summary(TOKEN, 876, COLUMNS)

    def test_rejects_ambiguous_cells_wrong_dates_and_invalid_hierarchy(self):
        for case in ('date', 'text', 'wrong_tag', 'duplicate', 'orphan', 'row_id', 'number'):
            sheet = deepcopy(self.sheet)
            row = sheet['rows'][1]
            if case == 'date':
                row['cells'][0]['value'] = '2027-02-29'
            elif case == 'text':
                sheet['columns'][1]['type'] = 'TEXT_NUMBER'
            elif case == 'wrong_tag':
                sheet['columns'][1]['tags'] = ['GANTT_END_DATE']
            elif case == 'duplicate':
                row['cells'].append(row['cells'][0])
            elif case == 'orphan':
                row['parentId'] = 125
            elif case == 'row_id':
                row['id'] = 123
            else:
                row['rowNumber'] = 3
            self.respond(sheet)
            with self.subTest(case=case), self.assertRaises(ValueError):
                fetch_summary(TOKEN, 876, COLUMNS)

    def test_rejects_bad_configuration_before_network_access(self):
        for token, path in (('', '/sheets/1'), ('a\nb', '/sheets/1'),
                            (TOKEN, 'https://example.com'), (TOKEN, '//example.com')):
            with self.assertRaises(ValueError):
                get_json(token, path)
        for sheet_id in (True, 0, -1, '876'):
            with self.assertRaises(ValueError):
                fetch_summary(TOKEN, sheet_id, COLUMNS)
        self.https.assert_not_called()

    def test_rejects_redirects_and_redacts_transport_failures(self):
        for failure in (Mock(status=302), Mock(status=401), OSError(TOKEN),
                        Mock(status=200, **{'read.return_value': TOKEN.encode()})):
            self.client.getresponse.side_effect = [failure]
            with self.assertRaises(ValueError) as error:
                get_json(TOKEN, '/workspaces/987/children')
            self.assertNotIn(TOKEN, str(error.exception))
            self.https.assert_called_once_with('api.smartsheet.com', timeout=30)
            self.client.request.assert_called_once()
            self.client.close.assert_called_once()
            self.https.reset_mock()

    def test_create_with_data_only_then_update_as_one_batch(self):
        self.respond({'resultCode': 0, 'result': {'id': 14, 'name': 'Example'}}, {'resultCode': 0})
        sheet = create_from_template(TOKEN, 7, 89, 'Example')
        rows = [{'id': 67, 'cells': [{'columnId': 42, 'value': '2027-01-04'}]}]
        write_initial_rows(TOKEN, sheet, rows)
        create, update = self.client.request.call_args_list
        self.assertEqual(create.args, ('POST', '/2.0/workspaces/7/sheets?include=data'))
        self.assertEqual(json.loads(create.kwargs['body']), {'name': 'Example', 'fromId': 89})
        self.assertEqual(update.args, ('PUT', '/2.0/sheets/14/rows?allowPartialSuccess=false'))
        self.assertEqual(json.loads(update.kwargs['body']), rows)

    def test_failed_writes_are_never_retried_and_server_text_is_private(self):
        self.client.getresponse.side_effect = [Mock(status=400, **{'read.return_value':
            json.dumps({'errorCode': 1234, 'message': TOKEN}).encode()})]
        with self.assertRaisesRegex(ValueError, '1234') as error:
            create_from_template(TOKEN, 7, 89, 'Example')
        self.assertNotIn(TOKEN, str(error.exception))
        self.client.request.assert_called_once()
        self.respond({'resultCode': 3, 'failedItems': [{}]})
        with self.assertRaises(ValueError):
            write_initial_rows(TOKEN, 14, [{}])
        self.assertEqual(self.client.request.call_count, 2)

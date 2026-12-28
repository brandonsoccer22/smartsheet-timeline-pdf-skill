from datetime import date
import unittest

from scripts.render_workload import build_report, overlap_windows, read_groups


def day(n):
    return date(2027, 1, n)


class OverlapTests(unittest.TestCase):
    def test_inclusive_boundary_and_one_day_milestone(self):
        rows = [('West', day(1), day(5)), ('North', day(5), day(8)),
                ('East', day(5), day(5))]
        self.assertEqual(overlap_windows(rows), [
            (day(5), day(5), ('East', 'North', 'West')),
        ])

    def test_multiple_tasks_count_once_and_gaps_are_preserved(self):
        rows = [('North', day(1), day(4)), ('North', day(2), day(5)),
                ('North', day(6), day(6)), ('North', day(8), day(9))]
        self.assertEqual(overlap_windows(rows), [])
        self.assertEqual(overlap_windows(rows + [('South', day(3), day(9))]), [
            (day(3), day(6), ('North', 'South')),
            (day(8), day(9), ('North', 'South')),
        ])

    def test_project_change_splits_windows_even_at_same_count(self):
        rows = [('North', day(1), day(4)), ('West', day(1), day(2)),
                ('East', day(3), day(4))]
        self.assertEqual(overlap_windows(rows), [
            (day(1), day(2), ('North', 'West')),
            (day(3), day(4), ('East', 'North')),
        ])


def project(name, sheet_id):
    return {'project': name, 'sheet_id': sheet_id,
            'groups': {'Design': [{'id': 11, 'name': 'Preliminary'}]}}


def summary(sheet_id):
    columns = ['Task Name', 'Start', 'Finish']
    cells = ['Preliminary', '2027-01-02T08:00:00Z', '2027-01-05T16:59:59Z']
    return {
        'sheetId': sheet_id, 'sheetName': f'Schedule {sheet_id}',
        'metadata': {'isSampled': False},
        'availableColumns': [{'index': i, 'title': t} for i, t in enumerate(columns)],
        'rows': [{'rowId': 11, 'rowNumber': 1, 'cells': [
            {'columnIndex': i, 'value': v} for i, v in enumerate(cells)
        ]}],
    }


def assigned(sheet_id, *names):
    sheet = summary(sheet_id)
    sheet['availableColumns'].append({'index': 3, 'title': 'Assigned To'})
    sheet['metadata'].update(rowsInSheet=len(names), filtersApplied='None',
                             columnsSelected='Task Name, Start, Finish, Assigned To')
    source = sheet['rows'][0]['cells']
    sheet['rows'] = []
    for i, name in enumerate(names, 1):
        cells = [dict(c) for c in source]
        cells[0]['value'] = f'Activity {sheet_id}.{i}'
        cells.append({'columnIndex': 3, 'value': name})
        sheet['rows'].append({'rowId': 10 + i, 'rowNumber': i, 'cells': cells})
    return sheet


class PeopleReportTests(unittest.TestCase):
    def setUp(self):
        self.profile = {'title': 'Assignments', 'projects': [
            {'project': 'North', 'sheet_id': 1, 'assignee_column': 'Assigned To'},
            {'project': 'South', 'sheet_id': 2, 'assignee_column': 'Assigned To'},
            {'project': 'West', 'excluded_reason': 'Missing assignment column.'},
        ]}
        self.north = assigned(1, 'Alex;Kim', 'ALEX', 'Kim', None)
        self.south = assigned(2, 'Alexis', 'Alex')
        self.sources = [self.south, self.north]

    def test_audit_groups_unowned_work_without_showing_contacts(self):
        sheet = assigned(1, 'Parent owner', '  ', 'TBD', ['Unassigned', 'Kim'], [], '—', None)
        parent, undated, milestone, shared, spacer, unnamed, task = sheet['rows']
        for child in sheet['rows'][1:]:
            child['parentId'] = parent['rowId']
        parent['cells'][0]['value'] = 'Assembly & test'
        undated['cells'][0]['value'] = '<Inspect>'
        undated['cells'] = undated['cells'][:1]
        milestone['cells'][2]['value'] = milestone['cells'][1]['value']
        spacer['cells'] = []
        unnamed['cells'][0]['value'] = ''
        sources = [sheet, self.south]
        html = build_report(self.profile, sources, day(1), check_assignments=True)
        self.assertIn('4 of 5 tasks without assignments', html)
        self.assertIn('Who should own this work?', html)
        self.assertIn('Assembly &amp; test', html)
        self.assertIn('All 2 tasks have an assignment.', html)
        for item in ('Row 2', '&lt;Inspect&gt;', 'Row 3', 'Untitled row', 'Activity 1.7'):
            self.assertIn(item, html)
        for item in ('Row 4', 'Row 5', 'Alex', 'Parent owner', 'Kim', 'radiogroup', 'overlap'):
            self.assertNotIn(item, html.split('<body>')[1])
        selector = build_report(self.profile, sources, day(1), people=True)
        self.assertIn('4 of 5 tasks without assignments', selector)
        self.assertIn('Activity 1.4', selector)
        self.assertNotIn('TBD', selector)
        self.assertNotIn('Unassigned', selector)
        selected = build_report(self.profile, sources, day(1), only_person='Alex')
        self.assertIn('4 of 5 tasks without assignments', selected)
        self.assertNotIn('Inspect', selected)
        self.assertNotIn('Assembly', selected)

    def test_audit_distinguishes_unknown_coverage_from_empty_cells(self):
        self.profile['projects'][0].pop('assignee_column')
        north = summary(1)
        north['metadata'].update(rowsInSheet=1, filtersApplied=None)
        html = build_report(self.profile, [north, assigned(2, '  ')], day(1), check_assignments=True)
        self.assertIn('Unable to verify assignments', html)
        self.assertIn('North · 1 unverified', html)
        self.assertIn('South · 1 unassigned', html)
        self.assertIn('Which column', html)
        self.assertIn('Preliminary', html)
        self.assertNotIn('No assigned activities', html)
        self.assertRaises(ValueError, build_report, self.profile, self.sources, day(1),
                          check_assignments=True, people=True)
        self.profile['projects'][0]['assignee_column'] = 'Missing'
        with self.assertRaisesRegex(ValueError, 'exact column'):
            build_report(self.profile, [north, self.south], day(1), check_assignments=True)

    def test_audit_rejects_incomplete_input_and_checks_no_match(self):
        with self.assertRaisesRegex(ValueError, '--check-assignments'):
            build_report(self.profile, [assigned(1, 'TBA'), assigned(2, None)], day(1),
                         only_person='Alex')
        self.north['metadata']['rowsInSheet'] += 1
        with self.assertRaisesRegex(ValueError, 'complete'):
            build_report(self.profile, self.sources, day(1), check_assignments=True)

    def test_single_person_exact_and_in_sheet_order(self):
        self.north['rows'].reverse()
        html = build_report(self.profile, self.sources, day(1), only_person='  alex  ')
        self.assertIn('2 of 2 projects shown', html)
        self.assertIn('Up to 2 at once', html)
        self.assertIn('Activity 2.2', html)
        self.assertLess(html.index('Activity 1.1'), html.index('Activity 1.2'))
        for text in ('Alexis', 'Kim', 'Activity 2.1', 'Activity 1.3', 'Activity 1.4'):
            self.assertNotIn(text, html)
        self.assertIn('Missing assignment column.', html)
        self.assertEqual(html.count('<details><summary>Assignment coverage'), 1)
        self.assertIn('2 projects checked · 1 excluded', html)
        self.assertLess(html.index('</details>'), html.index('role="radiogroup"'))
        self.assertIn('without assignments', html)
        with self.assertRaisesRegex(ValueError, 'No exact assignment'):
            build_report(self.profile, self.sources, day(1), only_person='Al')

    def test_selector_renders_each_person_once_and_preserves_display_names(self):
        self.south = assigned(2, 'Kim, Alex', 'Last, First')
        sources = [self.north, self.south]
        html = build_report(self.profile, sources, day(1), people=True)
        self.assertIn('aria-label="Person"', html)
        self.assertEqual(html.count('<h2>Alex</h2>'), 1)
        self.assertIn('<h2>Kim</h2>', html)
        self.assertIn('<h2>Last, First</h2>', html)
        self.profile['projects'][1]['assignee_separator'] = ','
        html = build_report(self.profile, sources, day(1), only_person='Kim')
        self.assertIn('Activity 2.1', html)
        self.assertNotIn('Activity 2.2', html)

    def test_connector_shared_contacts_keep_names_and_addresses_separate(self):
        alex, casey = ('alex' + '@example.invalid', 'casey' + '@example.invalid')
        shared = f'Alex Park <{alex}>, Gray, Casey <{casey}>'
        sources = [assigned(1, shared, f'Alex Park <{alex}>'),
                   assigned(2, f'Gray, Casey <{casey.upper()}>, Alex P <{alex}>;Sam\nTaylor')]
        picker = build_report(self.profile, sources, day(1), people=True)
        for label in ('Alex Park', 'Gray, Casey', 'Sam', 'Taylor'):
            self.assertIn(f'<h2>{label}</h2>', picker)
        self.assertEqual(picker.count('<h2>'), 4)
        self.assertEqual(picker.count('Activity 1.1'), 2)
        for who in ('Alex Park', 'alex p', alex.upper(), 'Gray, Casey', casey):
            with self.subTest(who=who):
                html = build_report(self.profile, sources, day(1), only_person=who)
                self.assertEqual(html.count('Activity 1.1'), 1)
                self.assertEqual(html.count('Activity 2.1'), 1)
                is_alex = who.lower().startswith('alex')
                self.assertEqual('Activity 1.2' in html, is_alex)
                self.assertNotIn('Casey' if is_alex else 'Alex', html)
                self.assertNotIn('@example.invalid', html)

    def test_incomplete_connector_contact_list_requires_review(self):
        address = 'alex' + '@example.invalid'
        sources = [assigned(1, f'Alex <{address}>, Casey'), self.south]
        with self.assertRaisesRegex(ValueError, 'incomplete contact list'):
            build_report(self.profile, sources, day(1), people=True)
        self.profile['projects'][0]['assignee_separator'] = ','
        html = build_report(self.profile, sources, day(1), only_person=address)
        self.assertIn('Activity 1.1', html)
        self.assertNotIn('Casey', html)

    def test_contact_identity_and_ambiguity(self):
        a = {'name': 'Sam <R>', 'email': 'sam1' + '@example.invalid'}
        b = dict(a, email='sam2' + '@example.invalid')
        sources = [assigned(1, [a, a, {'name': 'Kim'}], b), assigned(2, a['email'].upper())]
        for mode in ({'people': True}, {'only_person': 'Sam <R>'}):
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, 'Ambiguous'):
                build_report(self.profile, sources, day(1), **mode)
        html = build_report(self.profile, sources, day(1), only_person=a['email'])
        self.assertIn('Sam &lt;R&gt;', html)
        self.assertIn('2 of 2 projects shown', html)
        self.assertEqual(html.count('Activity 1.1'), 1)
        self.assertNotIn('Activity 1.2', html)
        self.assertNotIn('@', html.split('</style>')[1])

    def test_rollups_are_excluded_and_missing_dates_preserved(self):
        self.north['rows'][1]['parentId'] = 11
        self.south['rows'][1]['cells'][1]['value'] = None
        html = build_report(self.profile, self.sources, day(1), only_person='Alex')
        self.assertNotIn('Activity 1.1', html)
        self.assertIn('Activity 1.2', html)
        self.assertIn('Activity 2.2', html)
        self.assertIn('Assignments missing dates', html)
        self.assertIn('Insufficient coverage', html)
        self.north['rows'][1]['cells'][2]['value'] = None
        html = build_report(self.profile, self.sources, day(1), only_person='Alex')
        self.assertIn('Activity 1.2', html)
        self.assertNotIn('class="chart', html)

    def test_missing_or_incomplete_assignment_sources(self):
        for field, value in [('rowsInSheet', 7), ('isSampled', True), ('filtersApplied', 'Open'),
                             ('columnsSelected', 'Task Name, Start, Finish')]:
            sheet = assigned(1, 'Alex')
            sheet['metadata'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                build_report(self.profile, [sheet, self.south], day(1), people=True)
        self.north['rows'][1]['rowId'] = 11
        with self.assertRaisesRegex(ValueError, 'row numbers'):
            build_report(self.profile, self.sources, day(1), people=True)
        sources = [assigned(1, ''), assigned(2, None)]
        html = build_report(self.profile, sources, day(1), people=True)
        self.assertIn('No assigned activities found', html)
        self.assertNotIn('No overlap', html)
        self.profile['projects'][1].pop('assignee_column')
        with self.assertRaisesRegex(ValueError, 'assignee_column'):
            build_report(self.profile, sources, day(1), people=True)


class WorkloadReportTests(unittest.TestCase):
    def setUp(self):
        self.profile = {'title': 'Workload', 'projects': [project('North', 1)]}

    def test_escapes_project_names_and_resolves_rows_per_sheet(self):
        self.profile['projects'].append(project('East & <West>', 2))
        html = build_report(self.profile, [summary(2), summary(1)], day(1))
        self.assertIn('East &amp; &lt;West&gt;', html)
        self.assertNotIn('East & <West>', html)
        self.assertIn('North', html)

    def test_rejects_unreliable_snapshots(self):
        for case in ('sampled', 'wrong sheet', 'missing', 'duplicate', 'renamed', 'reversed'):
            data = summary(1)
            rows = data['rows']
            if case == 'sampled':
                data['metadata']['isSampled'] = True
            elif case == 'wrong sheet':
                data['sheetId'] = 2
            elif case == 'missing':
                rows.clear()
            elif case == 'duplicate':
                rows.append(rows[0])
            elif case == 'renamed':
                rows[0]['cells'][0]['value'] = 'Client review'
            else:
                rows[0]['cells'][2]['value'] = '2027-01-01'
            with self.subTest(case=case), self.assertRaises(ValueError):
                build_report(self.profile, [data], day(1))

    def test_rejects_duplicate_project_or_sheet(self):
        for extra, sheets in [(project('North', 2), [summary(1), summary(2)]),
                              (project('West', 1), [summary(1)])]:
            profile = dict(self.profile, projects=self.profile['projects'] + [extra])
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                build_report(profile, sheets, day(1))

    def test_single_group_omits_other_charts_and_escapes_coverage(self):
        self.profile['projects'].append(project('East & South', 2))
        self.profile['projects'][0]['groups']['Shop'] = [{'id': 11, 'name': 'Preliminary'}]
        sheets = [summary(1), summary(2)]
        report = build_report(self.profile, sheets, day(1), only_group='Shop')
        self.assertIn('Shop', report)
        self.assertNotIn('Design', report)
        self.assertIn('East &amp; South', report)
        with self.assertRaises(ValueError):
            build_report(self.profile, sheets, day(1), only_group='Unknown')

    def test_rejects_filtered_or_duplicate_snapshots(self):
        data = summary(1)
        with self.assertRaises(ValueError):
            build_report(self.profile, [data, data], day(1))
        data['metadata']['filtersApplied'] = 'Status=In Progress'
        with self.assertRaises(ValueError):
            build_report(self.profile, [data], day(1))

    def test_excluded_project_has_no_coverage_warning_or_count(self):
        self.profile['projects'].append({
            'project': 'West & <East>', 'sheet_id': 2, 'excluded_reason': 'Old <dates>.',
        })
        html = build_report(self.profile, [summary(1)], day(1))
        self.assertEqual(html.count('West &amp; &lt;East&gt;'), 1)
        self.assertIn('Old &lt;dates&gt;.', html)
        self.assertIn('1 of 1 projects shown', html)
        self.assertNotIn('No rows selected', html)
        self.assertNotIn('No overlap', html)
        self.assertIn('Insufficient coverage', html)
        with self.assertRaisesRegex(ValueError, 'Omit excluded'):
            build_report(self.profile, [summary(1), summary(2)], day(1))

    def test_exclusion_requires_an_explanation_instead_of_groups(self):
        for excluded in ({'project': 'West', 'excluded_reason': ' '},
                         {**project('West', 2), 'excluded_reason': 'Stale.'}):
            profile = dict(self.profile, projects=[project('North', 1), excluded])
            with self.subTest(excluded=excluded), self.assertRaises(ValueError):
                build_report(profile, [summary(1)], day(1))

    def test_full_section_uses_parent_span_and_collapsed_activities(self):
        entries = self.profile['projects'][0]['groups']['Design']
        entries[0]['summary'] = True
        north = summary(1)
        for index, (title, date) in enumerate([('Start', '2027-01-02'), ('End', '2027-01-05')], 2):
            entries.append({'name': title, 'id': 10 + index})
            north['rows'].append({
                'rowId': 10 + index, 'rowNumber': index, 'cells': [
                    {'columnIndex': 0, 'value': title}, {'columnIndex': 1, 'value': date},
                    {'columnIndex': 2, 'value': date},
                ],
            })
        self.profile['projects'].append(project('South', 2))
        sources = [north, summary(2)]
        parent, other = read_groups(self.profile, sources)['Design']
        self.assertEqual((parent.project, other.project), ('North', 'South'))
        self.assertEqual([child.name for child in parent.details], ['Start', 'End'])
        html = build_report(self.profile, sources, day(1))
        self.assertIn('<details><summary>', html)
        detail = html.split('<details>')[1].split('</details>')[0]
        self.assertIn('Start · Row 2', detail)
        self.assertIn('End · Row 3', detail)
        self.assertIn('Jan 2, 2027 – Jan 5, 2027', html.split('<ul>')[1])
        north['rows'][-1]['rowNumber'] = 4
        with self.assertRaisesRegex(ValueError, 'expected row 3, found row 4'):
            build_report(self.profile, sources, day(1))
        north['rows'][-1]['rowNumber'] = 3
        north['rows'][-1]['cells'][-1]['value'] = '2027-01-06'
        with self.assertRaisesRegex(ValueError, 'row 3 falls outside summary row 1'):
            build_report(self.profile, sources, day(1))

    def test_rejects_misplaced_or_incomplete_summary(self):
        task = {'id': 11, 'name': 'Preliminary'}
        parent = {**task, 'summary': True}
        for entries in ([parent], [task, parent], [parent, parent], [{**task, 'summary': 'true'}]):
            self.profile['projects'][0]['groups']['Design'] = entries
            with self.subTest(entries=entries), self.assertRaisesRegex(ValueError, 'summary'):
                build_report(self.profile, [summary(1)], day(1))

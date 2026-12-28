"""Show how the person picker works using only fictional schedules."""

from argparse import ArgumentParser
from datetime import date
from pathlib import Path

if __package__:
    from .render_workload import build_report
else:
    from render_workload import build_report


def example():
    """Three projects, shared assignments and gaps between tasks."""
    schedules = {
        'North Harbor': [
            ('Site survey', '2027-01-11', '2027-02-19', ['Alex Morgan']),
            ('Permit package', '2027-03-02', '2027-04-16', ['Jordan Lee']),
            ('Equipment review', '2027-05-03', '2027-05-28', ['Sam Rivera', 'Alex Morgan']),
        ],
        'West Park': [
            ('Site layout', '2027-02-08', '2027-03-12', ['Alex Morgan']),
            ('Design check', '2027-03-15', '2027-03-26', ['Jordan Lee', 'Sam Rivera']),
            ('Installation', '2027-06-14', '2027-07-09', ['Sam Rivera']),
            ('Final inspection', '2027-07-12', '2027-07-12', []),
        ],
        'East Ridge': [
            ('Survey review', '2027-02-15', '2027-02-26', ['Alex Morgan']),
            ('Drawing review', '2027-04-05', '2027-04-16', ['Jordan Lee']),
            ('Delivery', '2027-06-28', '2027-07-02', ['Sam Rivera']),
        ],
    }
    profile = {'title': 'Practice · Tasks by person',
               'note': 'All people, projects and dates are fictional. No Smartsheet connection was used.',
               'projects': []}
    summaries = []
    headers = ['Task Name', 'Start', 'Finish', 'Assigned To']
    for sheet_id, (name, tasks) in enumerate(schedules.items(), 1):
        profile['projects'].append({'project': name, 'sheet_id': sheet_id, 'assignee_column': headers[3]})
        rows = [{'rowId': 1, 'rowNumber': 1, 'cells': [{'columnIndex': 0, 'value': name}]}]
        for number, (task, start, end, names) in enumerate(tasks, 2):
            fields = [task, start, end, [{'name': person} for person in names]]
            rows.append({'rowId': number, 'rowNumber': number, 'parentId': 1,
                         'cells': [{'columnIndex': i, 'value': value} for i, value in enumerate(fields)]})
        summaries.append({'sheetId': sheet_id, 'rows': rows,
                          'metadata': {'isSampled': False, 'filtersApplied': None, 'rowsInSheet': len(rows),
                                       'columnsSelected': ', '.join(headers)},
                          'availableColumns': [{'title': h, 'index': i} for i, h in enumerate(headers)]})
    return profile, summaries


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--person', help='Show just one fictional person')
    args = parser.parse_args()
    try:
        html = build_report(*example(), date.today(), people=args.person is None, only_person=args.person)
        with args.output.open('x', encoding='utf-8') as f:
            f.write(html)
    except (OSError, ValueError) as err:
        parser.exit(1, f'Cannot create practice report: {err}\n')
    print(f'Fictional assignments saved to {args.output}. No Smartsheet changes.')


if __name__ == '__main__':
    main()

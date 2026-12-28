"""Find candidate starting dates in a native Smartsheet dependency schedule."""

from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path


def review(sheet, sheet_id, task='Task Name', start='Start', finish='Finish'):
    if sheet['sheetId'] != sheet_id:
        raise ValueError('Check the sheet ID.')
    metadata = sheet['metadata']
    if metadata['isSampled'] is not False or metadata['filtersApplied'] not in ('None', None, ''):
        raise ValueError('Use an unsampled, unfiltered sheet snapshot.')
    columns = sheet['availableColumns']
    native = [c for c in columns if c['type'] == 'PREDECESSOR']
    if len(native) != 1:
        raise ValueError('Verify the native Predecessor column. Text alone cannot establish dependencies.')
    required = [task, start, finish, native[0]['title']]
    selected = [s.strip() for s in metadata['columnsSelected'].split(',')]
    if not set(required).issubset(selected):
        raise ValueError(f'Read these columns together: {required}.')
    indexes = {c['title']: c['index'] for c in columns}
    rows = {row['rowId']: row for row in sheet['rows']}
    if not rows or len(rows) != len(sheet['rows']):
        raise ValueError('Check for missing or duplicate rows.')

    successors = defaultdict(list)
    candidates = []
    for row in sorted(rows.values(), key=lambda r: r['rowNumber']):
        number = row['rowNumber']
        cells = {c['columnIndex']: c['value'] for c in row['cells']}
        links = row['predecessors']
        if cells.get(native[0]['index']) and not links:
            raise ValueError(f'Check unresolved predecessors on row {number}.')
        for link in links or []:
            parent = link['rowId']
            if link.get('invalid') or parent not in rows or rows[parent]['rowNumber'] != link['rowNumber']:
                raise ValueError(f'Check dependency references on row {number}.')
            successors[parent].append(number)
        if not links:
            title = cells.get(indexes[task]) or '(untitled)'
            dates = [str(cells.get(indexes[key]) or 'missing')[:10] for key in (start, finish)]
            candidates.append((row['rowId'], f'{number}  {title}  |  {dates[0]} to {dates[1]}'))

    lines = [f"Sheet {sheet_id}  |  {len(rows)} of {metadata['rowsInSheet']} rows returned"]
    if len(rows) != metadata['rowsInSheet']:
        lines.append('Some rows were omitted. Verify coverage before relying on the list.')
    lines.append('Candidate inputs with direct successors')
    for row_id, label in candidates:
        if row_id in successors:
            targets = successors[row_id]
            kind = 'row' if len(targets) == 1 else 'rows'
            lines.append(f'{label}  |  drives {kind} {", ".join(map(str, targets))}')
    lines.append('Other rows without predecessors to check for headings or independent work')
    lines.extend(label for row_id, label in candidates if row_id not in successors)
    return '\n'.join(lines)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    parser.add_argument('--sheet-id', type=int, required=True)
    parser.add_argument('--task', default='Task Name')
    parser.add_argument('--start', default='Start')
    parser.add_argument('--finish', default='Finish')
    args = parser.parse_args()
    try:
        sheet = json.loads(args.summary.read_text(encoding='utf-8'))
        print(review(sheet, args.sheet_id, args.task, args.start, args.finish))
    except (KeyError, ValueError, TypeError, OSError) as exc:
        parser.exit(1, f'Cannot review schedule inputs: {exc}\n')


if __name__ == '__main__':
    main()

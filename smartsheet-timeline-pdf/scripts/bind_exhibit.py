"""Bind an ID-free exhibit layout to a complete snapshot of a copied schedule."""

from argparse import ArgumentParser
import json
from pathlib import Path


def bind(summary, layout, sheet_id):
    if (type(sheet_id) is not int or sheet_id <= 0 or type(summary.get('sheetId')) is not int
            or summary['sheetId'] != sheet_id):
        raise ValueError('Verify the new sheet ID against the snapshot.')
    if set(layout) != {'columns', 'sections', 'rows'}:
        raise ValueError('Use an unbound layout with only columns, sections and rows.')
    columns = layout['columns']
    if set(columns) != {'name', 'start', 'finish'} or not all(
            isinstance(title, str) and title.strip() for title in columns.values()):
        raise ValueError('Map name, start and finish to column titles.')
    matches = [c['index'] for c in summary['availableColumns'] if c['title'] == columns['name']]
    if len(matches) != 1:
        raise ValueError(f"Verify the task column {columns['name']!r}.")

    metadata = summary['metadata']
    if (metadata.get('isSampled') is not False or 'filtersApplied' not in metadata
            or metadata['filtersApplied'] not in (None, 'None', '')):
        raise ValueError('Read an unfiltered, unsampled snapshot of the complete sheet.')
    rows = summary['rows']
    if (not rows or len(rows) != len(layout['rows']) or metadata.get('rowsInSheet') != len(rows)
            or any(metadata.get(k, len(rows)) != len(rows) for k in ('rowsActual', 'rowsInFilter'))):
        raise ValueError('Snapshot and layout must include every sheet row, including section headings.')

    by_number = {}
    ids = set()
    for row in rows:
        number, row_id = row.get('rowNumber'), row.get('rowId')
        if (type(number) is not int or not 1 <= number <= len(rows) or number in by_number
                or type(row_id) is not int or row_id <= 0 or row_id in ids):
            raise ValueError('Check for missing or duplicate row numbers and row IDs.')
        by_number[number] = row
        ids.add(row_id)

    bound = []
    for number, entry in enumerate(layout['rows'], 1):
        if set(entry) - {'name', 'project_heading', 'section', 'label', 'milestone'}:
            raise ValueError(f'Layout row {number} contains IDs or unsupported fields.')
        if 'project_heading' in entry and (number != 1 or entry['project_heading'] is not True):
            raise ValueError('Only the first row can be marked project_heading:true.')
        row = by_number[number]
        names = [c.get('value') for c in row['cells'] if c['columnIndex'] == matches[0]]
        if len(names) != 1 or not isinstance(names[0], str) or not names[0].strip():
            raise ValueError(f'Row {number} needs one nonblank task title.')
        if not entry.get('project_heading') and entry.get('name') != names[0]:
            raise ValueError(f"Row {number} expected {entry.get('name')!r}, found {names[0]!r}. "
                             'Review the copied schedule and layout before binding.')
        bound.append({**entry, 'id': row['rowId'], 'name': names[0]})
    return {**layout, 'sheet_id': sheet_id, 'rows': bound}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    parser.add_argument('layout', type=Path)
    parser.add_argument('profile', type=Path)
    parser.add_argument('--sheet-id', type=int, required=True)
    args = parser.parse_args()
    try:
        summary = json.loads(args.summary.read_text(encoding='utf-8'))
        layout = json.loads(args.layout.read_text(encoding='utf-8'))
        profile = bind(summary, layout, args.sheet_id)
        with args.profile.open('x', encoding='utf-8') as out:
            json.dump(profile, out, indent=2, ensure_ascii=False)
            out.write('\n')
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
        parser.exit(1, f'Cannot bind exhibit layout: {exc}\n')


if __name__ == '__main__':
    main()

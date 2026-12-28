"""Draw an interim exhibit from one local Smartsheet Excel export.

Set export_stem to the exact filename without .xlsx and leave sheet_id null.
Set export_heading if the first task differs from the project name. This checks
the file and layout only. It cannot verify live IDs or recalculate dependencies.
"""

from argparse import ArgumentParser
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook

if __package__:
    from .bind_exhibit import bind
    from .render_exhibit import COLORS, _draw_exhibit, read
else:
    from bind_exhibit import bind
    from render_exhibit import COLORS, _draw_exhibit, read


def _date(value, row, title):
    if value is None:
        return None  # Section headings may have no dates.
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError) as exc:
        raise ValueError(f'Excel row {row} needs an Excel date or YYYY-MM-DD in {title}.') from exc


def _schedule(book, titles):
    matches = []
    for sheet in book.worksheets:
        header = next(sheet.values, ())
        if all(title in header for title in titles):
            if any(header.count(title) != 1 for title in titles):
                raise ValueError(f'Check duplicate schedule headers in {sheet.title!r}.')
            matches.append((sheet, [header.index(title) for title in titles]))
    if len(matches) != 1:
        raise ValueError(f'Expected exactly one worksheet with headers {titles!r} in row 1.')
    return matches[0]


def export_summary(path, layout, job):
    if job.get('sheet_id') is not None:
        raise ValueError('Use an offline project file with sheet_id set to null.')
    if path.suffix.lower() != '.xlsx' or path.stem != job.get('export_stem'):
        raise ValueError('Confirm export_stem matches the .xlsx filename without the extension.')
    titles = [layout['columns'][key] for key in ('name', 'start', 'finish')]
    if len(set(titles)) != 3:
        raise ValueError('Map three distinct task, start and finish columns.')
    rows = []
    with closing(load_workbook(path, read_only=True, keep_links=False)) as book:
        sheet, indexes = _schedule(book, titles)
        for n, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), 1):
            if n > len(layout['rows']):
                if any(cell is not None for cell in values):
                    raise ValueError(f'Unexpected data after the schedule in Excel row {n + 1}.')
                continue
            name, start, finish = (values[i] if i < len(values) else None for i in indexes)
            if n == 1 and layout['rows'][0].get('project_heading'):
                if 'export_heading' in job:
                    matches = name == job['export_heading']
                else:
                    matches = isinstance(name, str) and name.casefold() == job['project'].casefold()
                if not matches:
                    raise ValueError('Confirm the first task matches the project or set export_heading.')
            cells = [name, _date(start, n + 1, titles[1]), _date(finish, n + 1, titles[2])]
            rows.append({'rowNumber': n, 'rowId': n, 'cells': [
                {'columnIndex': i, 'value': v} for i, v in enumerate(cells)]})

    # Local positions satisfy the renderer interface. Never persist them as live IDs.
    return {'sheetId': 1, 'rows': rows,
            'metadata': {'isSampled': False, 'filtersApplied': None, 'rowsInSheet': len(rows)},
            'availableColumns': [{'index': i, 'title': s} for i, s in enumerate(titles)]}


def render_export(workbook, layout_path, project_path, output, as_of, colors_path=COLORS):
    layout, job = read(layout_path), read(project_path)
    summary = export_summary(workbook, layout, job)
    profile = bind(summary, layout, summary['sheetId'])
    _draw_exhibit(summary, profile, job, project_path, output, as_of, read(colors_path),
                  source='Excel export')


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ('workbook', 'layout', 'project', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--as-of', type=date.fromisoformat, required=True, help='export date, YYYY-MM-DD')
    parser.add_argument('--colors', type=Path, default=COLORS)
    args = parser.parse_args()
    try:
        render_export(args.workbook, args.layout, args.project, args.output, args.as_of, args.colors)
    except (AttributeError, BadZipFile, KeyError, OSError, OverflowError, TypeError, ValueError) as exc:
        parser.exit(1, f'Cannot draw exhibit from export: {exc}\n')


if __name__ == '__main__':
    main()

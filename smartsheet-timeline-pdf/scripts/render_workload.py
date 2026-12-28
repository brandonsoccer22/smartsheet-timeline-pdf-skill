"""Render a private, offline group or assignment review from saved Smartsheet summaries."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date, timedelta
from html import escape
import json
from pathlib import Path
import re

if __package__:
    from .render_timeline import schedule_rows
else:
    from render_timeline import schedule_rows


DAY = timedelta(days=1)
DEFAULT_COLUMNS = {'name': 'Task Name', 'start': 'Start', 'finish': 'Finish'}
PLACEHOLDERS = {'unassigned', 'not assigned', 'tbd', 'tba', 'to be determined',
                'to be assigned', 'none', 'n/a', 'unknown', '-', '–', '—', '?'}


@dataclass(frozen=True)
class Task:
    project: str
    name: str
    number: int
    start: date | None
    finish: date | None
    link: str
    details: tuple = ()


@dataclass
class AssignmentCheck:
    project: str
    available: bool
    gaps: list[tuple[int, str, str]]
    total: int = 0


def overlap_windows(intervals):
    """Return maximal inclusive spans with the same set of concurrent projects."""
    events = defaultdict(Counter)
    for project, start, finish in intervals:
        if finish < start:
            raise ValueError('Finish precedes start.')
        events[start][project] += 1
        events[finish + DAY][project] -= 1

    active = Counter()
    windows = []
    days = sorted(events)
    for start, stop in zip(days, days[1:]):
        active += events[start]  # Counter addition drops zero counts.
        if len(active) < 2:
            continue
        projects = tuple(sorted(active))
        if windows and windows[-1][2] == projects and windows[-1][1] + DAY == start:
            start = windows.pop()[0]
        windows.append((start, stop - DAY, projects))
    return windows


def _sources(profile, summaries):
    projects = profile['projects']
    names = [p['project'].strip().casefold() for p in projects]
    ids = [p['sheet_id'] for p in projects if 'sheet_id' in p]
    if not names or '' in names or len(set(names)) != len(names) or len(set(ids)) != len(ids):
        raise ValueError('Use one uniquely named project per distinct source sheet.')
    for p in projects:
        if 'excluded_reason' in p:
            reason = p['excluded_reason']
            if not isinstance(reason, str) or not reason.strip() or 'groups' in p:
                raise ValueError(f"Provide a reason instead of groups for excluded project {p['project']}.")
    included = [p for p in projects if 'excluded_reason' not in p]
    if not included:
        raise ValueError('Include at least one current project to compare schedules.')
    sources = {s['sheetId']: s for s in summaries}
    if {p['sheet_id'] for p in included} != set(sources) or len(sources) != len(summaries):
        raise ValueError('Provide exactly one snapshot per included project. Omit excluded sheets.')

    for project in included:
        sheet = sources[project['sheet_id']]
        if sheet['metadata'].get('filtersApplied') not in (None, 'None', ''):
            raise ValueError('Use unfiltered snapshots for schedule review.')
        link = sheet.get('permalink') or ''
        if not re.fullmatch(r'https://app\.smartsheet\.com/sheets/[a-zA-Z0-9_-]+', link):
            link = ''
        yield project, sheet, link


def read_groups(profile, summaries):
    groups = defaultdict(list)
    for project, sheet, link in _sources(profile, summaries):
        numbers = {r['rowId']: r['rowNumber'] for r in sheet['rows']}
        if not project['groups']:
            raise ValueError(f"Map at least one group for {project['project']}.")
        for group, entries in project['groups'].items():
            if not group.strip() or not entries or any(not e.get('name') for e in entries):
                raise ValueError('Each group needs a name and verified rows with expected task names.')
            if (any(type(e.get('summary', False)) is not bool for e in entries)
                    or any(e.get('summary') for e in entries[1:])
                    or (entries[0].get('summary') and len(entries) == 1)):
                raise ValueError(f"{project['project']} / {group} needs a leading summary:true "
                                 "followed by its activity rows, or an ordinary row list.")
            selection = {
                'sheet_id': project['sheet_id'],
                'columns': project.get('columns', DEFAULT_COLUMNS),
                'rows': [{'id': e['id'], 'name': e['name'], 'level': 0} for e in entries],
            }
            rows = schedule_rows(sheet, selection)
            tasks = [Task(project['project'], name, numbers[entry['id']], start, finish, link)
                     for entry, (name, start, finish, _) in zip(entries, rows)]
            if entries[0].get('summary'):
                parent, *details = tasks
                for expected, child in enumerate(details, parent.number + 1):
                    if child.number != expected:
                        raise ValueError(f'{parent.project} / {group} expected row {expected}, '
                                         f'found row {child.number}. Recheck the complete section in sheet order.')
                    if child.start < parent.start or child.finish > parent.finish:
                        raise ValueError(f'{parent.project} / {group} row {child.number} falls outside '
                                         f'summary row {parent.number}. Check dates and group membership.')
                tasks = [replace(parent, details=tuple(details))]
            groups[group].extend(tasks)
    return groups


def _contacts(value, separator):
    """Yield a display name and identity. Never split a contact's structured name."""
    if value is None:
        return
    if isinstance(value, dict) and 'values' in value:
        value = value['values']
    if isinstance(value, list):
        for item in value:
            yield from _contacts(item, None)
    elif isinstance(value, dict):
        name, email = ((value.get(key) or '').strip() for key in ('name', 'email'))
        if not name and not email:
            raise ValueError('Check the contact names and addresses in the assignment column.')
        yield name or email, (email or name).casefold()
    elif isinstance(value, str):
        # The connector flattens shared contacts as "Name <address>, Name <address>".
        # A comma inside a display name (Last, First) stays with that contact.
        entries = value.replace(separator, '\n').splitlines() if separator else [value]
        for entry in entries:
            parts = re.split(r'(?<=>)\s*,\s*', entry.strip()) if separator else [entry.strip()]
            matches = [re.fullmatch(r'(.+?)\s*<([^<>\s]+@[^<>\s]+)>', part) for part in parts]
            if all(matches):
                for match in matches:
                    yield match[1].strip(), match[2].casefold()
            elif len(parts) > 1 and any(matches):
                raise ValueError('Check the incomplete contact list in the assignment column.')
            elif label := entry.strip():
                yield label, label.casefold()
    else:
        raise ValueError('Read assignment values as contacts or complete names.')


def _assignment_columns(project, sheet, check_only):
    name = project['project']
    columns = project.get('columns', DEFAULT_COLUMNS)
    titles = [columns[k] for k in ('name', 'start', 'finish')]
    if not check_only or 'assignee_column' in project:
        titles.append(project.get('assignee_column'))
    if not all(isinstance(t, str) and t.strip() for t in titles) or len(set(titles)) != len(titles):
        raise ValueError(f'{name} needs distinct task, start, finish and assignee_column titles.')
    selected = sheet['metadata'].get('columnsSelected')
    if isinstance(selected, str):
        selected = None if selected.casefold() == 'all columns' else [s.strip() for s in selected.split(',')]
    indexes = []
    for title in titles:
        hits = [c['index'] for c in sheet['availableColumns'] if c['title'] == title]
        if len(hits) != 1 or (selected is not None and title not in selected):
            raise ValueError(f'{name} needs the exact column {title!r} in the snapshot.')
        indexes.append(hits[0])
    if len(set(indexes)) != len(titles):
        raise ValueError(f'{name} has duplicate column indexes.')
    if len(indexes) == 3:
        indexes.append(None)
    return indexes


def read_people(profile, summaries, only_person=None, *, check_only=False):
    """Keep actual assignments separate from manually selected group sections."""
    assignments, aliases, notes = defaultdict(list), defaultdict(dict), []
    flat, checks = [], []
    rollups = 0
    for project, sheet, link in _sources(profile, summaries):
        name, meta = project['project'], sheet['metadata']
        rows = sorted(sheet['rows'], key=lambda r: r['rowNumber'])
        if (meta.get('isSampled') is not False or 'filtersApplied' not in meta
                or meta.get('rowsInSheet') != len(rows)
                or any(meta.get(k, len(rows)) != len(rows) for k in ('rowsActual', 'rowsInFilter'))):
            raise ValueError(f'{name} needs a complete, unsampled and unfiltered sheet.')
        task, start, finish, owner = _assignment_columns(project, sheet, check_only)
        check = AssignmentCheck(name, owner is not None, [])
        checks.append(check)
        separator = project.get('assignee_separator', ';')
        if separator not in (';', ',', '\n'):
            raise ValueError('Use a semicolon, comma or newline for assignee_separator.')
        parents = {r['parentId'] for r in rows if r.get('parentId') is not None}
        seen, headings = set(), {}
        summaries_skipped = 0
        for n, row in enumerate(rows, 1):
            if (row['rowNumber'] != n or type(row['rowId']) is not int or row['rowId'] <= 0
                    or row['rowId'] in seen
                    or (row.get('parentId') is not None and row['parentId'] not in seen)):
                raise ValueError(f'Check {name} row numbers, IDs and parent links.')
            seen.add(row['rowId'])
            cells = {c['columnIndex']: c.get('value') for c in row['cells']}
            if len(cells) != len(row['cells']):
                raise ValueError(f'{name} row {n} has duplicate cells.')
            title = str(cells.get(task) or '').strip()
            block = headings.get(row.get('parentId'), '')
            if row['rowId'] in parents or row.get('hasChildren') or row.get('isParent'):
                headings[row['rowId']] = title or block or f'Row {n}'
                summaries_skipped += 1
                continue
            if not (title or cells.get(start) or cells.get(finish)):
                continue
            title = title or 'Untitled row'
            check.total += 1
            raw_owner = cells.get(owner) if check.available else None
            contacts = [(label, key) for label, key in _contacts(raw_owner, separator)
                        if key not in PLACEHOLDERS]
            if not contacts:
                check.gaps.append((n, block, title))
                continue
            if check_only:
                continue
            try:
                dates = [date.fromisoformat(cells[k][:10]) if cells.get(k) else None for k in (start, finish)]
            except (TypeError, ValueError) as exc:
                raise ValueError(f'Check the dates on {name} row {n}.') from exc
            if all(dates) and dates[1] < dates[0]:
                raise ValueError(f'{name} row {n} finishes before its start.')
            activity = Task(name, title, n, *dates, link)
            for label, identity in contacts:
                aliases[identity].setdefault(label.casefold(), label)
                if not assignments[identity] or assignments[identity][-1] != activity:
                    assignments[identity].append(activity)
        if summaries_skipped:
            rollups += summaries_skipped
        elif rows:
            flat.append(name)
        else:
            notes.append(f'{name} · Empty sheet.')
    if rollups:
        notes.append(f'Excluded {rollups} summary {"row" if rollups == 1 else "rows"}.')
    if flat:
        notes.append(f'No hierarchy detected for {", ".join(flat)}. Check for assignments on summary rows.')
    if only_person is not None:
        key = only_person.strip().casefold()
        matches = [person for person in aliases if key == person or key in aliases[person]]
        if not matches:
            raise ValueError('No exact assignment found. Check the name and run --check-assignments '
                             'before interpreting the workload.')
        if len(matches) > 1:
            raise ValueError('Ambiguous name. Choose the exact contact address.')
        assignments = {matches[0]: assignments[matches[0]]}
    groups = {}
    for identity, tasks in assignments.items():
        labels = aliases[identity]
        label = next((v for k, v in labels.items() if k != identity), next(iter(labels.values())))
        if label.casefold() in groups:
            raise ValueError('Ambiguous name. Choose an exact contact address with --person.')
        groups[label.casefold()] = (label, tasks)
    return dict(groups[k] for k in sorted(groups)), notes, checks


def assignment_status(checks, *, show_rows):
    """Keep missing tasks outside individual timelines, even in a filtered file."""
    result = []
    for check in checks:
        project = escape(check.project)
        count = len(check.gaps)
        tasks = f'{check.total} {"task" if check.total == 1 else "tasks"}'
        if not check.available:
            message = (f'Unable to verify assignments for {tasks}. '
                       'Which column or source records the people responsible?')
        elif count:
            message = (f'{count} of {tasks} without assignments. Who should own this work? '
                       'Confirm any rows that intentionally have no owner.')
        else:
            message = ('No task rows to check.' if not check.total else
                       'The task has an assignment.' if check.total == 1 else
                       f'All {tasks} have an assignment.')
        if not check.available or count:
            result.append(f'<p class="warning"><b>{project}</b>{message}</p>')
        elif show_rows:
            result.append(f'<p><strong>{project}</strong> · {message}</p>')
        if show_rows and count:
            rows = ''.join(f'<li><span>Row {n}</span>'
                           + (f'<strong>{escape(block)}</strong> · ' if block else '')
                           + f'{escape(title)}</li>' for n, block, title in check.gaps)
            state = 'unassigned' if check.available else 'unverified'
            expanded = ' open' if count <= 5 else ''
            result.append(f'<details{expanded}><summary>{project} · {count} {state}</summary>'
                          f'<ul>{rows}</ul></details>')
    return ''.join(result)


def fmt(day):
    return f'{day:%b} {day.day}, {day.year}'


def span(start, finish):
    return fmt(start) if start == finish else f'{fmt(start)} – {fmt(finish)}'


def render_group(group, tasks, projects, *, people=False):
    undated = [t for t in tasks if not (t.start and t.finish)]
    tasks = [t for t in tasks if t.start and t.finish]
    coverage = ''
    if undated:
        entries = ''.join(f'<li>{escape(t.project)} · Row {t.number} · {escape(t.name)}</li>'
                          for t in undated)
        coverage = (f'<h3>Assignments missing dates</h3><ul>{entries}</ul>'
                    '<p>These rows are excluded from the timeline and overlap counts.</p>')
    if not tasks:
        return f'<section><h2>{escape(group)}</h2>{coverage}</section>'
    windows = overlap_windows((t.project, t.start, t.finish) for t in tasks)
    mapped = {t.project for t in tasks}
    missing = [escape(name) for name in projects if name not in mapped]
    peak = max((len(names) for _, _, names in windows), default=1)
    first, last = min(t.start for t in tasks), max(t.finish for t in tasks)
    q_start = date(first.year, (first.month - 1) // 3 * 3 + 1, 1)
    boundaries = [q_start]
    while boundaries[-1] <= last:
        d = boundaries[-1]
        boundaries.append(date(d.year + 1, 1, 1) if d.month == 10 else date(d.year, d.month + 3, 1))

    def position(day):
        return 100 * (day - q_start).days / (boundaries[-1] - q_start).days

    def bounds(start, stop):
        return f'left:{position(start):.5f}%;width:{position(stop) - position(start):.5f}%'

    def grid(header=False):
        parts = []
        for a, b in zip(boundaries, boundaries[1:]):
            label = f'Q{(a.month + 2) // 3} {a.year}' if header else ''
            parts.append(f'<i style="{bounds(a, b)}">{label}</i>')
        return ''.join(parts)

    if missing:
        warning = 'No dated assignments found for' if people else 'No rows selected for'
        coverage += f'<p class="warning">{warning} {", ".join(missing)}. Work may be missing.</p>'
    lines = grid()

    def render_row(t):
        label = escape(t.project)
        if t.link:
            label = f'<a href="{escape(t.link)}" target="_blank" rel="noreferrer">{label}</a>'
        dates = span(t.start, t.finish)
        return f"""<div class="row">
            <div><b>{label}</b><small>{escape(t.name)} · Row {int(t.number)}</small></div>
            <div class="dates">{dates}</div>
            <div class="track">{lines}<em style="{bounds(t.start, t.finish + DAY)}"
                title="{dates}"></em></div></div>"""

    rows = []
    for t in tasks:
        rows.append(render_row(t))
        if t.details:
            count = len(t.details)
            noun = 'activity' if count == 1 else 'activities'
            rows.append(f'<details><summary>{count} {noun} for {escape(t.project)}</summary>'
                        + ''.join(render_row(child) for child in t.details) + '</details>')

    overlaps = ''.join(
        f'<li><b>{span(start, end)}</b><span>{len(names)} projects</span>'
        f'<div>{escape(", ".join(names))}</div></li>'
        for start, end, names in windows)
    if not overlaps:
        overlaps = '<li>No overlap among the selected dates.</li>'
    width = 515 + (len(boundaries) - 1) * 63
    peak_label = f'Up to {peak} at once' if peak > 1 else 'No overlap'
    if len(mapped) < 2:
        overlaps = '<li>At least two projects with dates are needed to compare schedules.</li>'
        peak_label = 'Insufficient coverage'
    density = ' long' if len(boundaries) > 11 else ''
    return f"""<section>
        <div class="heading"><h2>{escape(group)}</h2>
        <b>{len(mapped)} of {len(projects)} projects shown &nbsp; / &nbsp; {peak_label}</b></div>
        {coverage}
        <div class="scroll"><div class="chart{density}" style="min-width:{width}px">
        <div class="row axis"><div>Project / activity</div><div>Scheduled dates</div>
        <div class="track">{grid(True)}</div></div>{''.join(rows)}</div></div>
        <h3>Overlapping project dates</h3><ul>{overlaps}</ul>
        </section>"""


def build_report(profile, summaries, as_of, *, only_group=None, people=False, only_person=None,
                 check_assignments=False):
    if sum((people, only_group is not None, only_person is not None, check_assignments)) > 1:
        raise ValueError('Choose a group, a person, the people selector or an assignment check.')
    people = people or only_person is not None or check_assignments
    if people:
        groups, warnings, checks = read_people(profile, summaries, only_person, check_only=check_assignments)
    else:
        groups, warnings = read_groups(profile, summaries), []
    if only_group is not None:
        if only_group not in groups:
            raise ValueError(f'Unknown group. Choose one of {", ".join(groups)}.')
        groups = {only_group: groups[only_group]}
    projects = [p['project'] for p in profile['projects'] if 'excluded_reason' not in p]
    coverage = ''.join(
        f'<p class="warning"><b>Excluded from comparison · {escape(p["project"])}</b> '
        f'{escape(p["excluded_reason"])}</p>'
        for p in profile['projects'] if 'excluded_reason' in p)
    title = escape(profile['title'])
    styles = Path(__file__).with_name('workload.css').read_text(encoding='utf-8')
    target = 'Person' if people else 'Group'
    if people:
        coverage += ''.join(f'<p>{escape(w)}</p>' for w in warnings)
        if coverage:
            excluded = len(profile['projects']) - len(projects)
            coverage = (f'<details><summary>Assignment coverage · {len(projects)} '
                        f'{"project" if len(projects) == 1 else "projects"} checked · '
                        f'{excluded} excluded</summary>{coverage}</details>')
        coverage += assignment_status(checks, show_rows=only_person is None)
        if not groups and not check_assignments:
            coverage += '<p class="warning">No assigned activities found. Check the assignment columns.</p>'
    views = []
    for i, (group, tasks) in enumerate(groups.items()):
        views.append(f'<input type="radio" name="group" id="g{i}" {"checked" if not i else ""}>'
                     f'<label for="g{i}">{escape(group)}</label>'
                     f'{render_group(group, tasks, projects, people=people)}')
    note = f'<p>{escape(profile["note"])}</p>' if profile.get('note') else ''
    hint = ''
    if len(groups) > 1:
        hint = ('Choose a person to see their assigned tasks. ' if people
                else 'Choose a group to see its schedule. ')
    links = ('Project links open the source sheets. '
             if any(t.link for tasks in groups.values() for t in tasks) else '')
    hint += ('Dates include the finish day. Overlaps show when projects run together. '
             'Check staffing and hours before judging capacity.')
    display = f'<div class="views" role="radiogroup" aria-label="{target}">{"".join(views)}</div>'
    footer = f'{links}Print the selected view or save it as a PDF.'
    if check_assignments:
        hint = ('Each task needs at least one person. Summary rows and empty rows are skipped. '
                'Confirm exceptions such as holidays and waiting periods.')
        display = ''
        footer = 'Read-only assignment check. No schedules were changed.'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{styles}</style></head>
<body><main><header><div>Schedule review &nbsp; / &nbsp; {fmt(as_of)}</div><h1>{title}</h1>
<p>{hint}</p>{coverage}</header>
{display}
<footer>{note}<p>{footer}</p>
</footer></main></body></html>"""


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('profile', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('summaries', type=Path, nargs='+')
    parser.add_argument('--as-of', required=True, type=date.fromisoformat)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--group', help='Include only this exact group in the report')
    mode.add_argument('--people', action='store_true', help='Switch between assigned people')
    mode.add_argument('--person', help='Include only this exact contact name or address')
    mode.add_argument('--check-assignments', action='store_true',
                      help='Review work without a named person before filtering')
    args = parser.parse_args()
    try:
        profile = json.loads(args.profile.read_text(encoding='utf-8'))
        sheets = [json.loads(path.read_text(encoding='utf-8')) for path in args.summaries]
        report = build_report(profile, sheets, args.as_of, only_group=args.group,
                              people=args.people, only_person=args.person,
                              check_assignments=args.check_assignments)
        with args.output.open('x', encoding='utf-8') as out:
            out.write(report)
    except (KeyError, OSError, ValueError, TypeError, OverflowError, AttributeError) as exc:
        parser.exit(1, f'Cannot render workload review: {exc}\n')


if __name__ == '__main__':
    main()

"""Render a private, offline group review from saved Smartsheet summaries."""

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


@dataclass(frozen=True)
class Task:
    project: str
    name: str
    number: int
    start: date
    finish: date
    link: str
    details: tuple = ()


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


def read_groups(profile, summaries):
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

    groups = defaultdict(list)
    for project in included:
        sheet = sources[project['sheet_id']]
        if sheet['metadata'].get('filtersApplied') not in (None, 'None', ''):
            raise ValueError('Use unfiltered snapshots for group review.')
        link = sheet.get('permalink') or ''
        if not re.fullmatch(r'https://app\.smartsheet\.com/sheets/[a-zA-Z0-9_-]+', link):
            link = ''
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


def fmt(day):
    return f'{day:%b} {day.day}, {day.year}'


def span(start, finish):
    return fmt(start) if start == finish else f'{fmt(start)} – {fmt(finish)}'


def render_group(group, tasks, projects):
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

    coverage = ''
    if missing:
        coverage = f'<p class="warning">No rows selected for {", ".join(missing)}. Work may be missing.</p>'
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
        overlaps = '<li>At least two projects with dates are needed to compare this group.</li>'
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


def build_report(profile, summaries, as_of, *, only_group=None):
    groups = read_groups(profile, summaries)
    if only_group is not None:
        if only_group not in groups:
            raise ValueError(f'Unknown group. Choose one of {", ".join(groups)}.')
        groups = {only_group: groups[only_group]}
    projects = [p['project'] for p in profile['projects'] if 'excluded_reason' not in p]
    exclusions = ''.join(
        f'<p class="warning"><b>Excluded from comparison · {escape(p["project"])}</b> '
        f'{escape(p["excluded_reason"])}</p>'
        for p in profile['projects'] if 'excluded_reason' in p)
    title = escape(profile['title'])
    styles = Path(__file__).with_name('workload.css').read_text(encoding='utf-8')
    views = []
    for i, (group, tasks) in enumerate(groups.items()):
        views.append(f'<input type="radio" name="group" id="g{i}" {"checked" if not i else ""}>'
                     f'<label for="g{i}">{escape(group)}</label>{render_group(group, tasks, projects)}')
    note = f'<p>{escape(profile["note"])}</p>' if profile.get('note') else ''
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{styles}</style></head>
<body><main><header><div>Schedule review &nbsp; / &nbsp; {fmt(as_of)}</div><h1>{title}</h1>
<p>Dates include the finish day. Overlaps show when projects run together.
Check staffing and hours before judging capacity.</p>{exclusions}</header>
<div class="views" role="radiogroup" aria-label="Group">{''.join(views)}</div>
<footer>{note}<p>Project links open the source sheets. Print the selected group or save it as a PDF.</p>
</footer></main></body></html>"""


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('profile', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('summaries', type=Path, nargs='+')
    parser.add_argument('--as-of', required=True, type=date.fromisoformat)
    parser.add_argument('--group', help='Include only this exact group in the report')
    args = parser.parse_args()
    try:
        profile = json.loads(args.profile.read_text(encoding='utf-8'))
        sheets = [json.loads(path.read_text(encoding='utf-8')) for path in args.summaries]
        report = build_report(profile, sheets, args.as_of, only_group=args.group)
        with args.output.open('x', encoding='utf-8') as out:
            out.write(report)
    except (KeyError, OSError, ValueError, TypeError, OverflowError, AttributeError) as exc:
        parser.exit(1, f'Cannot render group review: {exc}\n')


if __name__ == '__main__':
    main()

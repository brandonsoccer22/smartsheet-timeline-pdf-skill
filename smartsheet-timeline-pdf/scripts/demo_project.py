"""Create a local practice PDF with three start dates and fictional calendar-day durations.

Layout takes 28 days. Design completes on the last layout day. Permit and drawing
reviews start the next day and run for 21 and 14 days respectively. Site preparation
takes 21 days. Assembly takes 42 days, then delivery takes seven. Installation starts
after both reviews, site preparation and delivery, and takes 14 days.
"""

from argparse import ArgumentParser
from datetime import date, timedelta
from pathlib import Path

if __package__:
    from .bind_exhibit import bind
    from .render_exhibit import COLORS, _draw_exhibit, read, title_block
else:
    from bind_exhibit import bind
    from render_exhibit import COLORS, _draw_exhibit, read, title_block


LAYOUT = Path(__file__).resolve().parents[1] / 'templates' / 'exhibit-layout.json'
DAY = timedelta(days=1)


def practice_schedule(design, site, assembly):
    def span(start, days):
        return start, start + (days - 1) * DAY

    layout = span(design, 28)
    review_start = layout[1] + DAY
    permit = span(review_start, 21)
    drawing = span(review_start, 14)
    prep = span(site, 21)
    equipment = span(assembly, 42)
    delivery = span(equipment[1] + DAY, 7)
    installation = span(max(permit[1], drawing[1], prep[1], delivery[1]) + DAY, 14)
    return {
        'Site layout': layout,
        'Design complete': (layout[1], layout[1]),
        'Site preparation': prep,
        'Installation': installation,
        'Permit review': permit,
        'Drawing review': drawing,
        'Assembly': equipment,
        'Delivery': delivery,
    }


def render_demo(output, *, project, owner, location, design, site, assembly):
    if output.suffix.lower() != '.pdf':
        raise ValueError('Choose a new .pdf filename.')
    layout = read(LAYOUT)
    schedule = practice_schedule(design, site, assembly)
    finish = schedule['Installation'][1]
    job = {
        'title': f'LOCAL DEMO - {project} - Practice schedule',
        'owner': owner, 'project': project, 'location': location,
        'caption': ['FICTIONAL SCHEDULE', 'CALENDAR DAYS'], 'exhibit': 'TEST ONLY',
        'firm_lines': [f'Design {design}', f'Site preparation {site}',
                       f'Assembly {assembly}', f'Practice finish {finish}'],
    }
    title_block(job)
    rows = []
    for number, item in enumerate(layout['rows'], 1):
        name = item.get('name', project)
        values = [name]
        if 'section' in item:
            values.extend(day.isoformat() for day in schedule.pop(name))
        rows.append({'rowNumber': number, 'rowId': number, 'cells': [
            {'columnIndex': i, 'value': v} for i, v in enumerate(values)]})
    if schedule:
        raise ValueError('The practice layout is missing activities.')
    summary = {
        'sheetId': 1, 'rows': rows,
        'availableColumns': [{'index': i, 'title': layout['columns'][role]}
                             for i, role in enumerate(('name', 'start', 'finish'))],
        'metadata': {'isSampled': False, 'filtersApplied': None, 'rowsInSheet': len(rows)},
    }
    profile = bind(summary, layout, summary['sheetId'])
    _draw_exhibit(summary, profile, job, LAYOUT, output, date.today(), read(COLORS), source='Local demo')
    return finish


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    for field in ('project', 'owner', 'location'):
        parser.add_argument('--' + field, required=True)
    for field in ('design', 'site', 'assembly'):
        parser.add_argument('--' + field, required=True, type=date.fromisoformat, metavar='YYYY-MM-DD')
    args = parser.parse_args()
    try:
        finish = render_demo(**vars(args))
    except (KeyError, ValueError, OSError, OverflowError) as exc:
        parser.exit(1, f'Cannot create practice PDF: {exc}\n')
    print(f'Local demo only. Practice finish {finish}. Saved {args.output}. No Smartsheet changes.')


if __name__ == '__main__':
    main()

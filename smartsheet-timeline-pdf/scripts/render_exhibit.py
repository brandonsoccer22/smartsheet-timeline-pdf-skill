"""Render a numbered, five-section engineering exhibit from a verified schedule."""

from argparse import ArgumentParser
from datetime import date, timedelta
from io import BytesIO
import json
from pathlib import Path
import re

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

if __package__:
    from .bind_exhibit import bind
    from .render_timeline import schedule_rows
else:
    from bind_exhibit import bind
    from render_timeline import schedule_rows


COLORS = Path(__file__).resolve().parents[1] / 'templates' / 'exhibit-colors.json'
LEFT, AXIS, RIGHT = 30, 220, 1194
WHITE, GRID = '#FFFFFF', '#999999'
FONT, BOLD = 'Helvetica', 'Helvetica-Bold'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sections_for(summary, profile):
    # Validate unplotted headings too. A new task must not silently disappear on refresh.
    layout = {key: profile[key] for key in ('columns', 'sections')}
    layout['rows'] = [{k: v for k, v in row.items() if k != 'id'} for row in profile['rows']]
    if bind(summary, layout, profile['sheet_id'])['rows'] != profile['rows']:
        raise ValueError('Sheet rows changed. Recheck the layout and bind the verified IDs again.')
    if len(profile['sections']) != 5:
        raise ValueError('The tabloid layout needs five sections.')
    sections = [[] for _ in profile['sections']]
    selected = [dict(r, level=0) for r in profile['rows'] if 'section' in r]
    data = schedule_rows(summary, dict(profile, rows=selected))
    for item, (name, start, finish, _) in zip(selected, data):
        section = item['section']
        if type(section) is not int or not 0 <= section < 5:
            raise ValueError(f"Row {item['id']} needs a section number from 0 through 4.")
        marker = item.get('milestone', False)
        if type(marker) is not bool or (marker and start != finish):
            raise ValueError(f"Recheck the milestone flag and dates on row {item['id']}.")
        sections[section].append((name, start, finish, marker))
    if not all(sections):
        raise ValueError('Each exhibit section needs at least one activity.')
    return sections


def calendar(sections):
    first = min(row[1] for section in sections for row in section)
    last = max(row[2] for section in sections for row in section)
    start = date(first.year, (first.month - 1) // 3 * 3 + 1, 1)
    months = [start]
    while months[-1] <= last or (months[-1].month - 1) % 3:
        d = months[-1]
        months.append(date(d.year + (d.month == 12), d.month % 12 + 1, 1))
        if len(months) > 37:
            raise ValueError('More than 36 months will crowd the exhibit. Review the date range.')

    def x(day):
        return AXIS + (day - start).days / (months[-1] - start).days * (RIGHT - AXIS)

    return months, x


def pack(section, x):
    # Number by sheet position, then allocate lanes by start date, longest bar first.
    items = []
    for number, (name, start, finish, marker) in enumerate(section, 1):
        a, b = x(start), x(finish + timedelta(days=1))
        if marker:
            center = min(RIGHT - 5, max(AXIS + 5, (a + b) / 2))
            a, b = center - 5, center + 5
        label = f'{number}  {name}'
        if stringWidth(label, BOLD, 7.5) + 6 > b - a:
            label = str(number)
        width = stringWidth(label, BOLD, 7.5)
        lo, hi, tx = a, b, (a + b) / 2
        inside = not marker and b - a >= width + 5
        if not inside:
            if b + 2 + width <= RIGHT:
                hi, tx = b + 2 + width, b + 2 + width / 2
            else:
                lo, tx = a - 2 - width, a - 2 - width / 2
        items.append((lo, hi, a, b, marker, tx, label, inside))

    ends, placed = [], []
    for lo, hi, *item in sorted(items, key=lambda t: (t[0], -t[1])):
        lane = next((i for i, end in enumerate(ends) if end + 2 <= lo), len(ends))
        if lane == len(ends):
            ends.append(hi)
        else:
            ends[lane] = hi
        placed.append((lane, *item))
    return len(ends), placed


def legend_layout(names, sections, lanes):
    captions = [[name + (' (milestone)' if marker else '') for name, _, _, marker in rows]
                for rows in sections]
    for size in (9, 8.5, 8, 7.5):
        widths = [max(stringWidth(heading, BOLD, 10) + 12,
                      max(stringWidth(label, FONT, size) for label in labels) + 34)
                  for heading, labels in zip(names, captions)]
        gap = min(40, (RIGHT - LEFT - sum(widths)) / 4)
        if gap >= 7:
            break
    else:
        raise ValueError('Shorten long display labels so the five legends fit side by side.')
    lefts = [LEFT + sum(widths[:i]) + i * gap for i in range(5)]
    # Reserve only the footer area actually occupied beneath each legend.
    floor = 0
    for left, width, labels in zip(lefts, widths, captions):
        clearance = 27
        if left < 858 and left + width > 560:
            clearance = 155
        elif left + width > 1070:
            clearance = 101
        floor = max(floor, clearance + 70 + len(labels) * 14)
    pitch = min(17, (672 - 5 * 8 - floor) / lanes)
    if pitch < 12:
        raise ValueError('The selected activities need more space than one tabloid page allows.')
    return list(zip(lefts, widths, captions)), size, pitch


def title_block(job):
    """Validate the exact text sizes used on the page, including before a new sheet exists."""
    if not isinstance(job['caption'], list) or len(job['caption']) != 2:
        raise ValueError('Provide two caption lines for the exhibit block.')
    lines = [
        ('owner', 135, job['owner'], 7),
        ('project', 117, job['project'], 8.5),
        ('location', 107, job['location'], 7),
        ('caption', 84, job['caption'][0], 10),
        ('caption', 71, job['caption'][1], 10),
        ('exhibit', 47, job['exhibit'], 17),
    ]
    for field, _, label, pt in [('title', 746, job['title'], 18), *lines]:
        width = RIGHT - LEFT if field == 'title' else 148
        if not isinstance(label, str) or not label.strip() or not label.isprintable():
            raise ValueError(f'Provide a printable {field} for the schedule.')
        if stringWidth(label, BOLD, pt) > width:
            raise ValueError(f'Use a shorter {field} label on the PDF.')
    return lines


def render_exhibit(summary, profile, project_path, output_path, as_of, colors_path=COLORS):
    job, colors = read(project_path), read(colors_path)
    if type(job.get('sheet_id')) is not int or job['sheet_id'] != profile['sheet_id']:
        raise ValueError('Check the project title block against this sheet ID.')
    return _draw_exhibit(summary, profile, job, project_path, output_path, as_of, colors)


def _draw_exhibit(summary, profile, job, project_path, output_path, as_of, colors, *,
                  source='Snapshot'):
    """Draw after the caller checks the title block against the source schedule."""
    names, sections = profile['sections'], sections_for(summary, profile)
    fills, ink = colors['sections'], colors['header']
    if len(fills) != 5 or not all(re.fullmatch('#[0-9a-fA-F]{6}', c)
                                  for c in [*fills, ink, colors['year'], colors['month']]):
        raise ValueError('Use five section fills and three header colors in #RRGGBB format.')
    months, x = calendar(sections)
    bands = [pack(section, x) for section in sections]
    legends, size, pitch = legend_layout(names, sections, sum(n for n, _ in bands))
    buf = BytesIO()
    c = Canvas(buf, pagesize=(1224, 792))
    c.setTitle(job['title'])
    c.setSubject(f'Interim schedule {source.lower()} {as_of.isoformat()}')

    def text(x0, y, label, font, pt, color, center=False, limit=None):
        if not label.strip() or not label.isprintable() or (limit and stringWidth(label, font, pt) > limit):
            raise ValueError(f'Check the length and formatting of {label!r}.')
        c.setFillColor(HexColor(color))
        c.setFont(font, pt)
        (c.drawCentredString if center else c.drawString)(x0, y, label)

    def box(left, bottom, w, h, fill, edge=GRID, weight=.5):
        c.setLineWidth(weight)
        c.setStrokeColor(HexColor(edge))
        if fill:
            c.setFillColor(HexColor(fill))
        c.rect(left, bottom, w, h, stroke=1, fill=int(bool(fill)))

    def header(a, b, y, label, fill, fg, font, pt):
        box(a, y, b - a, 20, fill)
        text((a + b) / 2, y + 10 - pt * .36, label, font, pt, fg, True, b - a - 2)

    box(7, 7, 1210, 778, None, '#000000', 1)
    box(13, 13, 1198, 766, None, '#000000')
    text(LEFT, 746, job['title'], BOLD, 18, '#000000', limit=RIGHT - LEFT)
    box(LEFT, 672, AXIS - LEFT, 40, ink)
    text(36, 698, 'Task Name', BOLD, 13, WHITE)
    for i, month in enumerate(months[:-1]):
        if i == 0 or month.month == 1:
            end = min(date(month.year + 1, 1, 1), months[-1])
            header(x(month), x(end), 712, str(month.year), colors['year'], ink, BOLD, 11)
        if i % 3 == 0:
            header(x(month), x(months[i + 3]), 692, f'Q{(month.month + 2) // 3}', ink, WHITE, BOLD, 10)
        header(x(month), x(months[i + 1]), 672, month.strftime('%b'), colors['month'], WHITE, FONT, 10)

    top = 672
    for title, fill, (lanes, bars) in zip(names, fills, bands):
        height = lanes * pitch + 8
        box(LEFT, top - height, AXIS - LEFT, height, fill)
        heading_size = 10 if stringWidth(title, BOLD, 10) <= AXIS - LEFT - 12 else 9
        text(36, top - height / 2 - 3.6, title, BOLD, heading_size, WHITE, limit=AXIS - LEFT - 12)
        box(AXIS, top - height, RIGHT - AXIS, height, WHITE)
        for i, month in enumerate(months[1:-1], 1):
            c.setLineWidth(.9 if i % 3 == 0 else .5)
            c.setStrokeColor(HexColor(GRID if i % 3 == 0 else '#D9D9D9'))
            c.line(x(month), top, x(month), top - height)
        for lane, a, b, marker, tx, label, inside in bars:
            cy = top - 4 - (lane + .5) * pitch
            h = pitch - 4
            if marker:
                path = c.beginPath()
                path.moveTo(a, cy)
                path.lineTo((a + b) / 2, cy + h / 2)
                path.lineTo(b, cy)
                path.lineTo((a + b) / 2, cy - h / 2)
                path.close()
                c.setFillColor(HexColor(fill))
                c.setStrokeColor(HexColor(WHITE))
                c.setLineWidth(.6)
                c.drawPath(path, fill=1, stroke=1)
            else:
                box(a, cy - h / 2, b - a, h, fill, WHITE, min(.6, (b - a) / 3))
            text(tx, cy - 2.75, label, BOLD, 7.5, WHITE if inside else ink, True)
        top -= height

    text(LEFT, top - 26, 'Legend - numbered subtasks for each task', BOLD, 12, ink)
    for title, fill, (a, w, labels) in zip(names, fills, legends):
        y = top - 56
        box(a, y, w, 20, fill)
        text(a + 6, y + 6, title, BOLD, 10, WHITE)
        y -= 14
        box(a, y, w, 14, '#E6E6E6')
        text(a + 12, y + 4, 'No.', BOLD, size - .5, ink, True)
        text(a + 29, y + 4, 'Subtask', BOLD, size - .5, ink)
        for num, label in enumerate(labels, 1):
            y -= 14
            box(a, y, w, 14, WHITE)
            c.line(a + 24, y, a + 24, y + 14)
            text(a + 12, y + 4, str(num), BOLD, size, fill, True)
            text(a + 29, y + 4, label, FONT, size, ink)

    # A new snapshot never inherits a previous engineer's sign-off or issue date.
    blue = ink
    box(566, 35, 155, 112, colors['year'], blue, 1.5)
    for _, y, label, pt in title_block(job):
        text(643.5, y, label, BOLD, pt, blue, True, 148)
    box(733, 36, 122, 49, WHITE, blue, 1.5)
    text(794, 74, 'INTERIM REVIEW ONLY', BOLD, 7, blue, True)
    text(794, 64, 'Not for construction, bidding', FONT, 6.5, blue, True)
    text(794, 56, 'or permitting', FONT, 6.5, blue, True)
    text(794, 43, f'{source} {as_of:%d %b %Y}', BOLD, 7, blue, True, 116)
    if job.get('logo'):
        base = project_path.parent.resolve()
        logo = (base / job['logo']).resolve()
        if Path(job['logo']).is_absolute() or not logo.is_relative_to(base):
            raise ValueError('The logo must be inside the project directory.')
        with Image.open(logo, formats=('PNG', 'JPEG')) as image:
            c.drawImage(ImageReader(image.copy()), 1090, 63, 109, 32,
                        preserveAspectRatio=True, anchor='c', mask='auto')
    address = job.get('firm_lines', [])
    if len(address) > 4:
        raise ValueError('At most four firm address lines fit the title block.')
    for i, line in enumerate(address):
        text(1144, 54 - i * 10, line, FONT, 8, ink, True, 125)
    c.showPage()
    c.save()
    with output_path.open('xb') as out:
        out.write(buf.getvalue())


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ('summary', 'profile', 'project', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--as-of', type=date.fromisoformat, required=True)
    parser.add_argument('--colors', type=Path, default=COLORS)
    args = parser.parse_args()
    try:
        render_exhibit(read(args.summary), read(args.profile), args.project, args.output,
                       args.as_of, args.colors)
    except (KeyError, OSError, TypeError, ValueError, AttributeError, OverflowError) as exc:
        parser.exit(1, f'Cannot render exhibit: {exc}\n')


if __name__ == '__main__':
    main()

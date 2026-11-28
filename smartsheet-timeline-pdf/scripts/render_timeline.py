from argparse import ArgumentParser
from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas


def load_rows(summary, profile):
    if summary['sheetId'] != profile['sheet_id']:
        raise ValueError('The profile specifies a different Smartsheet ID.')
    if summary['metadata']['isSampled'] is not False:
        raise ValueError('The connector result is sampled. Read the complete schedule.')
    indexes = {column['title']: column['index'] for column in summary['availableColumns']}
    name, start, finish = (indexes[profile['columns'][role]] for role in ('name', 'start', 'finish'))
    selected = profile['rows']
    ids = [entry['id'] for entry in selected]
    if not ids or len(ids) > 24 or len(set(ids)) != len(ids):
        raise ValueError('Select 1 to 24 distinct phase or milestone rows.')
    counts = Counter(row['rowId'] for row in summary['rows'])
    missing = [row_id for row_id in ids if counts[row_id] != 1]
    if missing:
        raise ValueError(f'Each selected row must occur exactly once. Check row IDs {missing}.')
    by_id = {row['rowId']: row for row in summary['rows']}
    rows = []
    for entry in selected:
        row_id = entry['id']
        cells = {cell['columnIndex']: cell['value'] for cell in by_id[row_id]['cells']}
        label = entry.get('label', cells.get(name))
        level = entry['level']
        if not label or level not in (0, 1, 2):
            raise ValueError(f'Row {row_id} requires a label and a level of 0, 1, or 2.')
        try:
            start_date = date.fromisoformat(cells[start][:10])
            finish_date = date.fromisoformat(cells[finish][:10])
        except (TypeError, KeyError, ValueError) as exc:
            raise ValueError(f'Row {row_id} ({label}) needs a valid start and finish date.') from exc
        if finish_date < start_date:
            raise ValueError(f'Row {row_id} ({label}) finishes before its start.')
        rows.append((label.removesuffix(':'), start_date, finish_date, level))
    return rows


def render(rows, title, palette_start_year, as_of, output):
    first_date = min(start for _, start, _, _ in rows)
    last_date = max(finish for _, _, finish, _ in rows)
    first_period = date(first_date.year, ((first_date.month - 1) // 2) * 2 + 1, 1)
    if last_date.year - first_date.year > 5:
        raise ValueError('A span over six calendar years cannot keep these headers legible on one page.')
    last_period_end = date(last_date.year + 1, 1, 1)
    width, height = 1224, 792
    left, right, axis = 42, 1182, 493
    year_top, period_top, graph_top = 654, 619, 590
    row_height = min(28, (graph_top - 80) / len(rows))
    graph_bottom = graph_top - row_height * len(rows)
    ink = '#15253A'
    muted = '#486078'
    palette = [
        ('#174477', '#FFFFFF'), ('#FFBA52', '#20232A'),
        ('#16634B', '#FFFFFF'), ('#CFBDF4', '#2C174C'),
        ('#A73535', '#FFFFFF'),
    ]
    period_labels = ['Jan-Feb', 'Mar-Apr', 'May-Jun', 'Jul-Aug', 'Sep-Oct', 'Nov-Dec']
    c = canvas.Canvas(str(output), pagesize=(width, height))
    c.setTitle(f'{title} | Timeline')

    def x(day):
        return axis + (day - first_period).days / (last_period_end - first_period).days * (right - axis)

    def rect(xpos, ypos, w, h, color, radius=0):
        c.setFillColor(HexColor(color))
        if radius:
            c.roundRect(xpos, ypos, w, h, radius, stroke=0, fill=1)
        else:
            c.rect(xpos, ypos, w, h, stroke=0, fill=1)

    def text(xpos, ypos, value, size=10, color=ink, bold=False, align='left'):
        font = 'Helvetica-Bold' if bold else 'Helvetica'
        c.setFillColor(HexColor(color))
        c.setFont(font, size)
        draw = {'left': c.drawString, 'center': c.drawCentredString, 'right': c.drawRightString}[align]
        draw(xpos, ypos, value)

    def line(x1, y1, x2, y2, color, thickness=.6):
        c.setStrokeColor(HexColor(color))
        c.setLineWidth(thickness)
        c.line(x1, y1, x2, y2)

    if c.stringWidth(title, 'Helvetica-Bold', 32) > right - left:
        raise ValueError('The timeline title is too wide for the page.')
    text(left, 733, title, 32, bold=True)
    text(left, 705, f'Schedule overview  |  {first_date:%B %Y} to {last_date:%B %Y}', 13, muted)
    text(right, 705, f'SMARTSHEET SNAPSHOT  /  {as_of:%b %d, %Y}'.upper(), 10, muted, True, 'right')
    line(left, 683, right, 683, '#CBD6E2')
    text(left, 601, 'PHASE / KEY ACTIVITY', 10, muted, True)
    text(axis - 16, 601, 'FINISH', 10, muted, True, 'right')

    for i, (name, start, finish, level) in enumerate(rows):
        top = graph_top - i * row_height
        bottom = top - row_height
        rect(left, bottom, right - left, row_height, '#EAF0F6' if level == 0 else ('#F6F8FB' if i % 2 else '#FFFFFF'))
        line(left, bottom, right, bottom, '#E0E7EF', .5)
        size = 10.5 if level < 2 else 9.5
        label_x = left + 8 + level * 13
        if c.stringWidth(name, 'Helvetica-Bold' if level == 0 else 'Helvetica', size) > axis - label_x - 86:
            raise ValueError(f'Use a shorter profile label for {name!r}.')
        text(label_x, bottom + 10, name, size, ink, level == 0)
        text(axis - 16, bottom + 10, finish.strftime('%b %d, %Y'), 9, muted, align='right')

    for year in range(first_period.year, last_date.year + 1):
        left_day = max(first_period, date(year, 1, 1))
        right_day = date(year + 1, 1, 1)
        xa, xb = x(left_day), x(right_day)
        fill, foreground = palette[(year - palette_start_year) % len(palette)]
        rect(xa, period_top, xb - xa, year_top - period_top, fill)
        text((xa + xb) / 2, 631, str(year), 15 if xb - xa >= 65 else 11, foreground, True, 'center')
        for n, label in enumerate(period_labels):
            start = date(year, n * 2 + 1, 1)
            if start < left_day:
                continue
            finish = right_day if n == 5 else date(year, n * 2 + 3, 1)
            xx, xx2 = x(start), x(finish)
            rect(xx, graph_top, xx2 - xx, period_top - graph_top, '#E8EEF5' if n % 2 else '#F1F5F9')
            text((xx + xx2) / 2, 601, label, 6.4, ink, align='center')
            line(xx, graph_bottom, xx, period_top, '#CDD9E5', .65)

    for year in range(first_period.year + 1, last_date.year + 1):
        xx = x(date(year, 1, 1))
        line(xx, graph_bottom, xx, period_top, '#687D94', .9)
        line(xx, period_top, xx, year_top, '#FFFFFF', 1.35)

    for i, (_, start, finish, level) in enumerate(rows):
        height_bar = 12 if level == 0 else (9 if level == 1 else 7)
        center = graph_top - (i + .5) * row_height
        color = '#253E5C' if level == 0 else ('#426A99' if level == 1 else '#677B93')
        if start == finish:
            center_x = x(start) + .5
            diamond = c.beginPath()
            diamond.moveTo(center_x, center + 4)
            diamond.lineTo(center_x + 4, center)
            diamond.lineTo(center_x, center - 4)
            diamond.lineTo(center_x - 4, center)
            diamond.close()
            c.setFillColor(HexColor(color))
            c.drawPath(diamond, stroke=0, fill=1)
        else:
            rect(x(start), center - height_bar / 2, x(finish + timedelta(days=1)) - x(start), height_bar, color, height_bar / 2)

    line(right, graph_bottom, right, graph_top, '#CDD9E5')
    line(left, 55, right, 55, '#CBD6E2')
    text(left, 34, 'Dates are from the Smartsheet schedule. Two-month headers begin in January. Selected phases and activities are shown.', 9, muted)
    text(right, 34, 'LANDSCAPE  /  17 × 11 IN', 9, muted, True, 'right')
    c.showPage()
    c.save()


def main():
    parser = ArgumentParser(description='Render a one-page Smartsheet project timeline.')
    parser.add_argument('summary', type=Path, help='Smartsheet US get_sheet_summary structured content (JSON)')
    parser.add_argument('profile', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--as-of', type=date.fromisoformat, required=True)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError(f'Output already exists: {args.output}')
        summary = json.loads(args.summary.read_text(encoding='utf-8'))
        profile = json.loads(args.profile.read_text(encoding='utf-8'))
        render(load_rows(summary, profile), profile['title'], profile['palette_start_year'],
               args.as_of, args.output)
    except (KeyError, OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()

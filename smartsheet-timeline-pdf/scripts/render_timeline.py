from argparse import ArgumentParser
from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path
import re

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


def load_style(path):
    style = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(style, dict) or style.keys() - {'year_colors', 'bar_colors', 'logo', 'exhibit'}:
        raise ValueError('Use a style object with year_colors, bar_colors, logo or exhibit.')

    def is_color(value):
        return isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value)

    if 'year_colors' in style:
        years = style['year_colors']
        if not isinstance(years, list) or not years or not all(
                isinstance(pair, list) and len(pair) == 2 and all(map(is_color, pair)) for pair in years):
            raise ValueError('year_colors needs a list of [background, text] pairs in #RRGGBB.')
    if 'bar_colors' in style:
        bars = style['bar_colors']
        if not isinstance(bars, list) or len(bars) != 3 or not all(map(is_color, bars)):
            raise ValueError('bar_colors needs three #RRGGBB colors for levels 0, 1 and 2.')
    if 'exhibit' in style:
        label = style['exhibit']
        if not isinstance(label, str) or not label.strip() or not label.isprintable():
            raise ValueError('exhibit needs a single line of text.')
    if 'logo' in style:
        name = style['logo']
        if not isinstance(name, str) or Path(name).is_absolute():
            raise ValueError('logo needs a relative file path.')
        base = path.parent.resolve()
        logo = (base / name).resolve()
        if not logo.is_relative_to(base) or not logo.is_file():
            raise ValueError('Provide an existing logo file under the style directory.')
        with Image.open(logo, formats=('PNG', 'JPEG')) as image:
            style['logo'] = ImageReader(image.copy())
    return style


def load_rows(summary, profile):
    if not 1 <= len(profile['rows']) <= 24:
        raise ValueError('Select 1 to 24 distinct phase or milestone rows.')
    return schedule_rows(summary, profile)


def schedule_rows(summary, profile):
    """Read a verified selection without a page-size limit for cross-project reports."""
    if summary['sheetId'] != profile['sheet_id']:
        raise ValueError('The profile specifies a different Smartsheet ID.')
    if summary['metadata']['isSampled'] is not False:
        raise ValueError('The connector result is sampled. Read the complete schedule.')
    indexes = {column['title']: column['index'] for column in summary['availableColumns']}
    name, start, finish = (indexes[profile['columns'][role]] for role in ('name', 'start', 'finish'))
    selected = profile['rows']
    ids = [entry['id'] for entry in selected]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError('Select distinct phase or milestone rows.')
    counts = Counter(row['rowId'] for row in summary['rows'])
    missing = [row_id for row_id in ids if counts[row_id] != 1]
    if missing:
        raise ValueError(f'Each selected row must occur exactly once. Check row IDs {missing}.')
    by_id = {row['rowId']: row for row in summary['rows']}
    rows = []
    for entry in selected:
        row_id = entry['id']
        cells = {cell['columnIndex']: cell['value'] for cell in by_id[row_id]['cells']}
        if 'name' in entry and entry['name'] != cells.get(name):
            raise ValueError(f"Recheck row {row_id}. Expected task {entry['name']!r}.")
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


def render(rows, title, palette_start_year, as_of, output, period='two-month', *, style=None):
    style = load_style(style) if style is not None else {}
    first_date = min(start for _, start, _, _ in rows)
    last_date = max(finish for _, _, finish, _ in rows)
    if period == 'quarterly':
        months_per_period = 3
        period_labels = ['Q1', 'Q2', 'Q3', 'Q4']
        period_note = 'Quarterly headers begin in January.'
    else:
        months_per_period = 2
        period_labels = ['Jan-Feb', 'Mar-Apr', 'May-Jun', 'Jul-Aug', 'Sep-Oct', 'Nov-Dec']
        period_note = 'Two-month headers begin in January.'
    first_month = ((first_date.month - 1) // months_per_period) * months_per_period + 1
    first_period = date(first_date.year, first_month, 1)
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
    palette = style.get('year_colors', [
        ('#174477', '#FFFFFF'), ('#FFBA52', '#20232A'),
        ('#16634B', '#FFFFFF'), ('#CFBDF4', '#2C174C'),
        ('#A73535', '#FFFFFF'),
    ])
    bars = style.get('bar_colors', ['#253E5C', '#426A99', '#677B93'])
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

    title_right = right
    if 'logo' in style:
        logo_left = right - 165
        title_right = logo_left - 18
        c.drawImage(style['logo'], logo_left, 721, 165, 44,
                    preserveAspectRatio=True, anchor='e', mask='auto')
    if c.stringWidth(title, 'Helvetica-Bold', 32) > title_right - left:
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
            start = date(year, n * months_per_period + 1, 1)
            if start < left_day:
                continue
            next_month = start.month + months_per_period
            finish = right_day if next_month > 12 else date(year, next_month, 1)
            xx, xx2 = x(start), x(finish)
            rect(xx, graph_top, xx2 - xx, period_top - graph_top, '#E8EEF5' if n % 2 else '#F1F5F9')
            text((xx + xx2) / 2, 601, label, 9 if period == 'quarterly' else 6.4, ink, align='center')
            line(xx, graph_bottom, xx, period_top, '#CDD9E5', .65)

    for year in range(first_period.year + 1, last_date.year + 1):
        xx = x(date(year, 1, 1))
        line(xx, graph_bottom, xx, period_top, '#687D94', .9)
        line(xx, period_top, xx, year_top, '#FFFFFF', 1.35)

    for i, (_, start, finish, level) in enumerate(rows):
        height_bar = 12 if level == 0 else (9 if level == 1 else 7)
        center = graph_top - (i + .5) * row_height
        color = bars[level]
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
    note = f'Dates are from the Smartsheet schedule. {period_note} Selected phases and activities are shown.'
    stamp = style.get('exhibit', 'LANDSCAPE  /  17 × 11 IN')
    stamp_size = 11 if 'exhibit' in style else 9
    room = right - left - c.stringWidth(note, 'Helvetica', 9) - 18
    if c.stringWidth(stamp, 'Helvetica-Bold', stamp_size) > room:
        raise ValueError('Use a shorter exhibit label for the footer.')
    text(left, 34, note, 9, muted)
    text(right, 34, stamp, stamp_size, muted, True, 'right')
    c.showPage()
    c.save()


def main():
    parser = ArgumentParser(description='Render a one-page Smartsheet project timeline.')
    parser.add_argument('summary', type=Path, help='Smartsheet US get_sheet_summary structured content (JSON)')
    parser.add_argument('profile', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--as-of', type=date.fromisoformat, required=True)
    parser.add_argument('--period', choices=('two-month', 'quarterly'), default='two-month')
    parser.add_argument('--style', type=Path, help='Optional local JSON style template')
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError(f'Output already exists: {args.output}')
        summary = json.loads(args.summary.read_text(encoding='utf-8'))
        profile = json.loads(args.profile.read_text(encoding='utf-8'))
        render(load_rows(summary, profile), profile['title'], profile['palette_start_year'],
               args.as_of, args.output, args.period, style=args.style)
    except (KeyError, OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()

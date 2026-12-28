"""Turn chat answers into a private project draft. This helper never contacts Smartsheet."""

from argparse import ArgumentParser
from datetime import date
from pathlib import Path
import re
from shutil import copyfile
from tempfile import mkdtemp

from PIL import Image

if __package__:
    from . import settings as cfg
    from .create_project import inputs
    from .exhibit_from_api import save_json
    from .render_exhibit import read
else:
    import settings as cfg
    from create_project import inputs
    from exhibit_from_api import save_json
    from render_exhibit import read


def questions(starter, layout):
    """Expose only the blank starter's prompts. Never reuse dates from a completed job."""
    project = starter['project']
    if starter.get('name') or project.get('sheet_id') is not None or any(
            project.get(field) for field in ('title', 'owner', 'project', 'location')):
        raise ValueError('Choose a blank project starter, separate from any existing job.')
    fields = {}
    rows = set()
    for item in starter['starts']:
        n = item['row']
        key = item.get('key', f'row-{n}')
        if (type(n) is not int or not 2 <= n <= len(layout['rows']) or n in rows
                or item['task'] != layout['rows'][n-1]['name'] or item.get('date')
                or not re.fullmatch(r'[a-z][a-z0-9-]*', key) or key in fields):
            raise ValueError('Check the blank starter dates and task mapping against the layout.')
        fields[key] = item
        rows.add(n)
    if not fields:
        raise ValueError('No starting dates are configured.')
    return fields


def collect(args, starter, layout):
    fields = questions(starter, layout)
    dates = {}
    for key, value in args.start:
        if key not in fields or key in dates:
            raise ValueError('Use each configured start key once.')
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError(f'Clarify the complete calendar date for {key}.')
        try:
            dates[key] = date.fromisoformat(value)
        except ValueError:
            raise ValueError(f'Check the calendar date for {key}.') from None

    project = starter['project']
    exhibit = args.exhibit or project.get('exhibit')
    missing = [label for label, value in [('Project name', args.project), ('Owner', args.owner),
               ('Location', args.location), ('Exhibit label', exhibit)] if not value or not value.strip()]
    for key, item in fields.items():
        if key not in dates:
            missing.append(f"{item.get('label', item['task'])}  [--start {key}]")
    if missing:
        print('Still needed in chat')
        for label in missing:
            print('  ' + label)
        if exhibit:
            print('Exhibit label selected:', exhibit)
        return None

    if starter.get('workspace_id') is None:
        raise ValueError('This starter has no destination. Verify a private workspace and template '
                         'before preparing a live job, or use demo_project.py for practice.')
    name = args.project.strip()
    location = args.location.strip()
    title = args.title or f'{name} - {location} - Project Schedule'
    sheet_name = args.sheet_name or name
    if args.test:
        sheet_name = 'TEST ONLY - ' + sheet_name
        title = 'TEST ONLY - ' + title
        exhibit = 'TEST ONLY'
    job = dict(project, owner=args.owner.strip().upper(), project=(args.short_name or name).upper(),
               location=location.upper(), exhibit=exhibit.strip().upper(), title=title)
    starts = [{'row': item['row'], 'task': item['task'], 'date': dates[key].isoformat()}
              for key, item in fields.items()]
    request = dict(name=sheet_name, workspace_id=starter['workspace_id'], project=job, starts=starts)
    inputs(request, layout)
    print('Private schedule:', sheet_name)
    print('Title:', title)
    print('PDF labels:', ' | '.join(job[k] for k in ('project', 'owner', 'location', 'exhibit')))
    for key, item in fields.items():
        print(f"{item.get('label', item['task'])}  {dates[key]:%B %d, %Y}")
    return request


def prepare(request, starter_path):
    """Keep user text out of paths and isolate each draft from any completed project."""
    job = request['project']
    if job.get('logo'):
        base = starter_path.parent.resolve()
        logo = (base / job['logo']).resolve()
        if Path(job['logo']).is_absolute() or not logo.is_relative_to(base):
            raise ValueError('Use a logo within the starter folder.')
        with Image.open(logo, formats=('PNG', 'JPEG')) as image:
            filename = 'logo.png' if image.format == 'PNG' else 'logo.jpg'
            image.verify()
        job = dict(job, logo=filename)
    slug = re.sub('[^a-z0-9]+', '-', request['name'].lower()).strip('-') or 'schedule'
    root = cfg.ROOT / 'profiles' / 'jobs'
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix=slug + '-', dir=root))
    if job.get('logo'):
        copyfile(logo, folder / job['logo'])
    draft = folder / 'request.json'
    save_json(draft, dict(request, project=job))
    output = cfg.ROOT / 'output' / 'pdf' / (folder.name + '.pdf')
    print('Local draft only. Preview with')
    print('uv run scripts/create_project.py', draft.relative_to(cfg.ROOT).as_posix(),
          output.relative_to(cfg.ROOT).as_posix())
    return draft, output


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--starter', type=Path, help='Override the blank starter beside the configured layout')
    for field in ('project', 'owner', 'location', 'exhibit', 'title', 'sheet-name', 'short-name'):
        parser.add_argument('--' + field)
    parser.add_argument('--start', nargs=2, action='append', default=[], metavar=('KEY', 'YYYY-MM-DD'))
    parser.add_argument('--test', action='store_true', help='Label both sheet and exhibit as tests')
    parser.add_argument('--prepare', action='store_true', help='Save a private draft when complete')
    args = parser.parse_args(argv)
    try:
        layout_path = cfg.ROOT / cfg.settings()['EXHIBIT_LAYOUT']
        starter_path = args.starter or layout_path.with_name('new-project-starter.json')
        if not starter_path.is_file():
            raise ValueError('Locate the approved starter and destination for this template first.')
        request = collect(args, read(starter_path), read(layout_path))
        if args.prepare and request is not None:
            return prepare(request, starter_path)
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as exc:
        parser.exit(1, f'Check project details: {exc}\n')


if __name__ == '__main__':
    main()

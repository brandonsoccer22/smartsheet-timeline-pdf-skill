"""Read a saved US Smartsheet schedule and bind, render or save a private snapshot."""

from argparse import ArgumentParser
from datetime import date
import json
from pathlib import Path

if __package__:
    from . import settings as cfg
    from .bind_exhibit import bind
    from .render_exhibit import read, render_exhibit
    from .smartsheet_api import fetch_summary
else:
    import settings as cfg
    from bind_exhibit import bind
    from render_exhibit import read, render_exhibit
    from smartsheet_api import fetch_summary


def save_json(path, data):
    with path.open('x', encoding='utf-8') as out:
        json.dump(data, out, indent=2, ensure_ascii=False)
        out.write('\n')


def run(args):
    settings = cfg.settings()
    token = settings[cfg.TOKEN]
    if not token:
        raise ValueError('Run uv run scripts/setup.py first.')
    layout_path = getattr(args, 'layout', None) or cfg.ROOT / settings['EXHIBIT_LAYOUT']
    template = cfg.template_id(settings[cfg.TEMPLATE]) if settings[cfg.TEMPLATE] else None
    if args.command == 'snapshot':
        sheet_id = args.sheet_id
        columns = read(layout_path)['columns']
        output = args.output
    else:
        if not args.project and not settings['EXHIBIT_PROJECT']:
            raise ValueError('Set EXHIBIT_PROJECT or pass --project with a private job JSON.')
        project = args.project or cfg.ROOT / settings['EXHIBIT_PROJECT']
        sheet_id = read(project)['sheet_id']
        rows_path = project.with_name(project.stem + '-rows.json')
        if args.command == 'bind':
            if not template and not args.existing_sheet:
                raise ValueError('Set a native template or verify the existing job and use --existing-sheet.')
            layout = read(layout_path)
            columns = layout['columns']
            output = rows_path
        else:
            if not rows_path.is_file():
                raise ValueError('Run the bind command once for this project before rendering.')
            profile = read(rows_path)
            if type(sheet_id) is not int or profile['sheet_id'] != sheet_id:
                raise ValueError('The bound rows belong to a different project sheet.')
            columns = profile['columns']
            output = args.output

    if type(sheet_id) is not int or sheet_id <= 0 or sheet_id == template:
        raise ValueError('Use the numeric ID of a saved sheet, separate from the native template.')
    if output.exists():
        raise ValueError('Choose a fresh output path. Existing files are never overwritten.')
    summary = fetch_summary(token, sheet_id, columns, assignee_column=getattr(args, 'assignee_column', None))
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.command == 'snapshot':
        save_json(output, summary)
    elif args.command == 'bind':
        if not args.existing_sheet and summary.get('source') != {'type': 'template', 'id': template}:
            raise ValueError('The sheet source does not match the configured native template. Verify the job.')
        save_json(output, bind(summary, layout, sheet_id))
    else:
        colors = args.colors or cfg.ROOT / settings['EXHIBIT_COLORS']
        render_exhibit(summary, profile, project, output, date.today(), colors)
    print(f"Sheet {sheet_id}, version {summary['version']}, {len(summary['rows'])} rows. Saved {output}.")


def main():
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    binding = commands.add_parser('bind', help='Pin the row IDs once for a verified project')
    binding.add_argument('--existing-sheet', action='store_true',
                         help='Bind a verified existing schedule without claiming a template origin')
    rendering = commands.add_parser('render', help='Refresh a PDF using previously verified rows')
    rendering.add_argument('--colors', type=Path)
    snapshot = commands.add_parser('snapshot', help='Save task dates and optional assignments for local reports')
    snapshot.add_argument('--sheet-id', type=int, required=True)
    snapshot.add_argument('--assignee-column',
                          help='Exact assignment column title. Private snapshots may include contact emails.')
    for command in (binding, rendering):
        command.add_argument('--project', type=Path, help='Override the configured project JSON')
    for command in (rendering, snapshot):
        command.add_argument('output', type=Path)
    for command in (binding, snapshot):
        command.add_argument('--layout', type=Path, help='Override the configured column or layout JSON')
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, AttributeError, KeyError, OSError, TypeError, OverflowError) as exc:
        parser.exit(1, f'Cannot {args.command}: {exc}\n')


if __name__ == '__main__':
    main()

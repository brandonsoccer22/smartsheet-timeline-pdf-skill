"""Create one owner-only project from a native template and render its verified exhibit."""

from argparse import ArgumentParser
from datetime import date
from pathlib import Path
import re
from urllib.parse import urlencode

if __package__:
    from . import settings as cfg, smartsheet_api as api
    from .bind_exhibit import bind
    from .exhibit_from_api import save_json
    from .render_exhibit import read, render_exhibit, title_block
    from .setup import resolve_template
else:
    import settings as cfg
    import smartsheet_api as api
    from bind_exhibit import bind
    from exhibit_from_api import save_json
    from render_exhibit import read, render_exhibit, title_block
    from setup import resolve_template


def owner(token, kind, asset):
    query = f'/shares?assetType={kind}&assetId={asset}'
    if kind == 'sheet':
        query += '&sharingInclude=WORKSPACE'
    result = api.get_json(token, query)
    items = result['items']
    if (not items or result.get('lastKey') or
            any(x['type'] != 'USER' or x['accessLevel'] != 'OWNER' for x in items) or
            len({x['userId'] for x in items}) != 1):
        raise ValueError(f'The {kind} must be private to a single owner.')
    # The shares endpoint can encode user IDs as decimal strings.
    user = items[0]['userId']
    return api._number(int(user) if isinstance(user, str) and user.isdecimal() else user)


def destination(token, workspace, name):
    meta = api.get_json(token, f'/workspaces/{workspace}/metadata')
    if meta['id'] != workspace or meta['accessLevel'] != 'OWNER':
        raise ValueError('Choose a workspace you own.')
    user = owner(token, 'workspace', workspace)
    params = {'childrenResourceTypes': 'sheets,templates'}
    seen = set()
    while True:
        page = api.get_json(token, f'/workspaces/{workspace}/children?' + urlencode(params))
        if any(item['name'].strip().casefold() == name.casefold() for item in page['data']):
            raise ValueError('A sheet or template already has this name. Check it before continuing.')
        key = page.get('lastKey')
        if not key:
            return user, meta.get('name')
        if key in seen:
            raise ValueError('Repeated workspace listing page.')
        seen.add(key)
        params['lastKey'] = key


def check_private(token, sheet, workspace, user):
    if owner(token, 'workspace', workspace) != user or owner(token, 'sheet', sheet) != user:
        raise ValueError('Sheet or workspace ownership changed.')
    published = api.get_json(token, f'/sheets/{sheet}/publish')
    if any(published[k] is not False for k in
           ('readOnlyLiteEnabled', 'readOnlyFullEnabled', 'readWriteEnabled', 'icalEnabled')):
        raise ValueError('The new sheet has publishing enabled.')
    rules = api.get_json(token, f'/sheets/{sheet}/automationrules?includeAll=true')
    if rules['totalCount'] != 0 or rules.get('data'):
        raise ValueError('Review unexpected automation rules before continuing.')


def inputs(request, layout):
    """Require an explicit mapping by row number AND exact template task name."""
    if set(request) != {'workspace_id', 'name', 'starts', 'project'}:
        raise ValueError('Supply workspace_id, name, starts and project for a new sheet.')
    api._number(request['workspace_id'])
    name = request['name']
    if not name.strip() or name.strip() != name or not name.isprintable() or len(name) > 50:
        raise ValueError('Use a nonblank sheet name of up to 50 characters.')
    if not layout['rows'] or layout['rows'][0].get('project_heading') is not True:
        raise ValueError('The first row must be the variable project heading.')
    job = request['project']
    if job.get('sheet_id') is not None:
        raise ValueError('Leave the new project sheet ID unset.')
    title_block(job)
    starts = {}
    for item in request['starts']:
        n = item['row']
        if (type(n) is not int or not 2 <= n <= len(layout['rows']) or n in starts
                or item['task'] != layout['rows'][n-1]['name']):
            raise ValueError('Match each distinct start row and exact task to the layout.')
        starts[n] = date.fromisoformat(item['date']).isoformat()
    if not starts:
        raise ValueError('Select the independent start dates.')
    return starts


def inspect_schedule(raw, layout, sheet, template, workspace, name, starts):
    """Verify the full native dependency graph before using any row or column ID."""
    if (raw['id'] != sheet or sheet == template or raw['name'] != name
            or raw['workspace']['id'] != workspace or raw['accessLevel'] != 'OWNER'
            or raw['source']['id'] != template or raw['source']['type'].lower() != 'template'
            or raw['dependenciesEnabled'] is not True):
        raise ValueError('Verify new sheet identity, origin, ownership and native dependencies.')
    cols = api._columns(raw['columns'], [layout['columns'][k] for k in ('name', 'start', 'finish')])
    by_id = {c['id']: c for c in raw['columns']}
    if by_id[cols[0]['id']].get('primary') is not True:
        raise ValueError('The heading must use the primary task column.')
    for col, tag in zip(cols[1:], ('GANTT_START_DATE', 'GANTT_END_DATE')):
        if tag not in by_id[col['id']].get('tags', []):
            raise ValueError('Check native scheduling columns.')
    pred, = [c['id'] for c in raw['columns'] if c['type'] == 'PREDECESSOR']
    duration, = [c['id'] for c in raw['columns'] if c['type'] == 'DURATION']
    rows = raw['rows']
    summary = {'sheetId': sheet, 'permalink': raw.get('permalink'), 'availableColumns': cols,
               'metadata': {'isSampled': False, 'filtersApplied': None, 'rowsInSheet': raw['totalRowCount']},
               'rows': [api._row(r, cols) for r in rows]}
    profile = bind(summary, layout, sheet)
    numbers = {row['id']: row['rowNumber'] for row in rows}
    parents = {row['parentId'] for row in rows if row.get('parentId')}
    graph, edits, independent = {}, [], set()
    for row in rows:
        n = row['rowNumber']
        cells = {c['columnId']: c for c in row['cells']}
        parent = row.get('parentId')
        if parent is not None and numbers.get(parent, n) >= n:
            raise ValueError('Unresolved parent in the new sheet.')
        cell = cells.get(pred, {})
        links = (cell.get('objectValue') or {}).get('predecessors', [])
        if cell.get('value') and not links:
            raise ValueError('Could not resolve all predecessors.')
        for link in links:
            if (link.get('invalid') or link['rowId'] not in numbers
                    or link.get('rowNumber', numbers[link['rowId']]) != numbers[link['rowId']]):
                raise ValueError('A predecessor does not resolve within this project.')
        # Summary durations recalculate when their children move.
        span = None if row['id'] in parents else cells.get(duration, {}).get('value')
        if span not in (None, '') and not links:
            independent.add(n)
        # Critical-path membership is a calculated outcome of moving the starts.
        fixed_links = [{k: v for k, v in link.items() if k != 'inCriticalPath'} for link in links]
        graph[n] = (row['id'], parent, span, fixed_links)
        if n == 1:
            change = {'columnId': cols[0]['id'], 'value': name}
        elif n in starts:
            if n not in independent:
                raise ValueError(f'Row {n} must be an independent task with a duration.')
            change = {'columnId': cols[1]['id'], 'value': starts[n]}
        else:
            continue
        target = cells[change['columnId']]
        if target.get('formula') or target.get('linkInFromCell'):
            raise ValueError(f'Row {n} contains a formula or linked input.')
        edits.append({'id': row['id'], 'cells': [change]})
    if independent != set(starts):
        raise ValueError(f'Provide every independent start. Expected rows {sorted(independent)}.')
    if not any(entry[3] for entry in graph.values()):
        raise ValueError('No dependency links found in the new sheet.')
    return summary, profile, graph, edits


def create(request_path, output, apply=False):
    settings = cfg.settings()
    template = cfg.template_id(settings[cfg.TEMPLATE])
    token = settings[cfg.TOKEN]
    if not token:
        raise ValueError('Run setup before creating a project.')
    request = read(request_path)
    layout = read(cfg.ROOT / settings['EXHIBIT_LAYOUT'])
    colors = cfg.ROOT / settings['EXHIBIT_COLORS']
    read(colors)
    starts = inputs(request, layout)
    name, workspace = request['name'], request['workspace_id']
    folder = request_path.parent
    if request['project'].get('logo'):
        logo = Path(request['project']['logo'])
        if (logo.is_absolute() or not (folder / logo).resolve().is_relative_to(folder.resolve())
                or not (folder / logo).is_file()):
            raise ValueError('Check the project logo in the request folder.')
    files = ('creation.json', 'project.json', 'project-rows.json', 'before.json', 'after.json')
    if output.suffix.lower() != '.pdf' or output.exists() or any((folder / file).exists() for file in files):
        raise ValueError('Use a fresh project directory and PDF. Check any previous creation first.')
    # Without a stored parent, verify the template directly in the destination.
    resolve_template(token, str(template), settings[cfg.PARENT] or f'workspace:{workspace}')
    user, workspace_name = destination(token, workspace, name)
    print(f'Private workspace {workspace_name or workspace!r}, template {template}, new sheet {name!r}.')
    for n, start in starts.items():
        print(f"Row {n}  {layout['rows'][n-1]['name']}  {start}")
    if not apply:
        print('Preview only. No changes made.')
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    # Reserve the job before the POST. Never retry an uncertain creation or target an existing ID.
    save_json(folder / 'creation.json', {'name': name, 'template_id': template, 'workspace_id': workspace})
    sheet = api.create_from_template(token, workspace, template, name)
    print(f'Created sheet {sheet}. Check this project before retrying any failed step.', flush=True)
    project = folder / 'project.json'
    save_json(project, dict(request['project'], sheet_id=sheet))

    def read_new(stage):
        check_private(token, sheet, workspace, user)
        raw = api.get_json(token, f'/sheets/{sheet}?include=source,objectValue&level=2&pageSize=500')
        result = inspect_schedule(raw, layout, sheet, template, workspace, name, starts)
        save_json(folder / (stage + '.json'), raw)
        if api.get_json(token, f'/sheets/{sheet}/version')['version'] != raw['version']:
            raise ValueError('Project changed during verification. Review the newly created sheet.')
        return result

    _, _, graph, edits = read_new('before')
    api.write_initial_rows(token, sheet, edits)
    summary, profile, final_graph, _ = read_new('after')
    if graph != final_graph or profile['rows'][0]['name'] != name:
        raise ValueError('Check the title, IDs, hierarchy, task durations and native dependencies.')
    by_number = {r['rowNumber']: r['cells'] for r in summary['rows']}
    if any(by_number[n][1]['value'][:10] != value for n, value in starts.items()):
        raise ValueError('Smartsheet changed a requested start. Check the working calendar.')
    save_json(folder / 'project-rows.json', profile)
    render_exhibit(summary, profile, project, output, date.today(), colors)
    if re.fullmatch(r'https://app\.smartsheet\.com/sheets/[A-Za-z0-9_-]+', summary.get('permalink') or ''):
        print(summary['permalink'])
    finish = max((cells[2]['value'] or '')[:10] for cells in by_number.values())
    print(f'Latest scheduled finish {finish}.')
    print(f'Verified {len(graph)} rows and {sum(len(g[3]) for g in graph.values())} links. Saved {output}.')
    return sheet


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('request', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--apply', action='store_true', help='Create a new sheet and set the reviewed dates')
    args = parser.parse_args()
    try:
        create(args.request, args.output, args.apply)
    except (AttributeError, KeyError, TypeError, ValueError, OSError, OverflowError) as exc:
        parser.exit(1, f'Project stopped: {exc}\n')


if __name__ == '__main__':
    main()

"""Smartsheet US transport and version-checked read-only schedule snapshots."""

from contextlib import closing
from datetime import datetime
from http.client import HTTPException, HTTPSConnection
import json


def get_json(token: str, path: str) -> dict:
    """Get one API object from a relative Smartsheet endpoint."""
    if not isinstance(path, str) or not path.startswith(('/sheets/', '/workspaces/', '/folders/', '/shares?')):
        raise ValueError('Expected a relative Smartsheet resource path.')
    return _request(token, 'GET', path)


def _request(token, method, path, payload=None):
    """One request, with no redirects or automatic retries of non-idempotent writes."""
    if (not isinstance(token, str) or not token or not token.isascii()
            or not token.isprintable() or ' ' in token):
        raise ValueError('Set SMARTSHEET_ACCESS_TOKEN to a valid Smartsheet access token.')
    # A fixed HTTPS origin and no redirect handling keep the bearer token on this host.
    try:
        with closing(HTTPSConnection('api.smartsheet.com', timeout=30)) as client:
            headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}
            body = None
            if payload is not None:
                headers['Content-Type'] = 'application/json'
                body = json.dumps(payload, allow_nan=False).encode('utf-8')
            client.request(method, '/2.0' + path, body=body, headers=headers)
            response = client.getresponse()
            status = response.status
            result = json.loads(response.read())
    except (HTTPException, OSError, ValueError, TypeError):
        # Do not surface server bodies, headers or low-level errors containing credentials.
        raise ValueError('Smartsheet request failed. Check connectivity, token and sheet access.') from None
    if status not in (200, 201):
        code = result.get('errorCode') if isinstance(result, dict) else None
        detail = f', error {code}' if type(code) is int else ''
        raise ValueError(f'Smartsheet {method} failed (HTTP {status}{detail}).')
    if not isinstance(result, dict):
        raise ValueError('Expected a Smartsheet JSON object.')
    return result


def create_from_template(token, workspace_id, template_id, name):
    """Create only with sheet data and formatting. Never copy rules or recipients."""
    path = f'/workspaces/{_number(workspace_id)}/sheets?include=data'
    response = _request(token, 'POST', path, {'name': name, 'fromId': _number(template_id)})
    if response.get('resultCode') != 0 or response['result']['name'] != name:
        raise ValueError('Creation result is uncertain. Inspect the destination before retrying.')
    return _number(response['result']['id'])


def write_initial_rows(token, sheet_id, changes):
    """Send the validated heading and independent starts together, without partial success."""
    path = f'/sheets/{_number(sheet_id)}/rows?allowPartialSuccess=false'
    response = _request(token, 'PUT', path, changes)
    if response.get('resultCode') != 0 or response.get('failedItems'):
        raise ValueError('Incomplete row update. Check the new sheet before proceeding.')


def _number(value, minimum=1):
    if type(value) is not int or value < minimum:
        raise ValueError('Invalid Smartsheet ID, count, version or position.')
    return value


def _columns(schema, titles):
    selected = []
    for title, tag in zip(titles, (None, 'GANTT_START_DATE', 'GANTT_END_DATE', None)):
        matches = [c for c in schema if c['title'] == title]
        if len(matches) != 1:
            if len(selected) == 3:
                raise ValueError('Select one existing assignee column by its exact title.')
            raise ValueError('Check the mapped task, start and finish column titles.')
        c = matches[0]
        if len(selected) == 3 and c['type'] not in ('CONTACT_LIST', 'MULTI_CONTACT_LIST', 'TEXT_NUMBER'):
            raise ValueError('Use a contact or text column for assignments.')
        if tag and (c['type'] not in ('DATE', 'ABSTRACT_DATETIME') or
                    any(tag in (other.get('tags') or []) and other is not c for other in schema)):
            raise ValueError('Use the native start and finish date columns.')
        selected.append({'id': _number(c['id']), 'index': _number(c['index'], 0),
                         'title': title, 'type': c['type']})
    if any(len({c[key] for c in selected}) != len(titles) for key in ('id', 'index')):
        raise ValueError('Select distinct schedule columns.')
    return selected


def _contact(obj):
    """Retain identity only, excluding contact IDs, images and other API details."""
    if not isinstance(obj, dict) or obj.get('objectType', 'CONTACT') != 'CONTACT':
        raise ValueError('Invalid assignment contact.')
    contact = {k: obj[k].strip() for k in ('name', 'email')
               if isinstance(obj.get(k), str) and obj[k].strip()}
    if not contact:
        raise ValueError('Assignment contact has no name or email.')
    return contact


def _assignment(cell, kind):
    value, display = cell.get('value'), cell.get('displayValue')
    obj = cell.get('objectValue')
    if kind == 'MULTI_CONTACT_LIST':
        if isinstance(obj, dict) and obj.get('objectType') == 'MULTI_CONTACT':
            contacts = obj.get('values')
            if isinstance(contacts, list) and contacts:
                return [_contact(c) for c in contacts]
            if contacts == [] and not (value or display):
                return None
        if obj is not None or value or display:
            raise ValueError('Missing structured multi-contact assignments. Refresh the snapshot.')
        return None
    if kind == 'CONTACT_LIST':
        email = value if isinstance(value, str) and '@' in value else None
        if isinstance(obj, dict):
            return [_contact(dict(obj, name=obj.get('name') or display, email=obj.get('email') or email))]
        if email:
            return [_contact({'name': display, 'email': email})]
    if value is None:
        value = display
    if value is None or isinstance(value, str) and not value.strip():
        return None
    if not isinstance(value, str):
        raise ValueError('Expected an assignment name or contact.')
    return value.strip()


def _row(row, selected):
    values = {}
    for cell in row['cells']:
        key = _number(cell['columnId'])
        if key in values:
            raise ValueError('Duplicate schedule cell.')
        values[key] = cell
    cells = [{'columnIndex': c['index'], 'value': values.get(c['id'], {}).get('value')}
             for c in selected[:3]]
    for cell in cells[1:]:
        value = cell['value']
        if value is not None:
            try:
                # Keep the project calendar day, without local timezone conversion.
                datetime.fromisoformat(value.removesuffix('Z'))
            except (ValueError, AttributeError):
                raise ValueError('Expected ISO dates in the schedule.') from None
    if len(selected) == 4:
        column = selected[3]
        assignment = _assignment(values.get(column['id'], {}), column['type'])
        cells.append({'columnIndex': column['index'], 'value': assignment})
    result = {'rowNumber': _number(row['rowNumber']), 'rowId': _number(row['id']), 'cells': cells}
    if row.get('parentId') is not None:
        result['parentId'] = _number(row['parentId'])
    return result


def fetch_summary(token: str, sheet_id: int, columns: dict, *, assignee_column=None) -> dict:
    """Return only the mapped schedule columns, with live sheet, row and parent IDs."""
    _number(sheet_id)
    try:
        titles = [columns[role] for role in ('name', 'start', 'finish')]
        if not all(isinstance(t, str) and t.strip() for t in titles) or len(set(titles)) != 3:
            raise ValueError('Map three distinct task, start and finish columns.')
        include = 'source'
        if assignee_column is not None:
            if not isinstance(assignee_column, str) or not assignee_column.strip() or assignee_column in titles:
                raise ValueError('Map a separate nonblank assignee column.')
            titles.append(assignee_column)
            include = 'source,objectValue&level=2'
        rows, ids = [], set()
        page = 1
        while True:
            sheet = get_json(token, f'/sheets/{sheet_id}?include={include}&pageSize=500&page={page}')
            if _number(sheet['id']) != sheet_id:
                raise ValueError('Smartsheet returned the wrong sheet.')
            current = (_number(sheet['version'], 0), _number(sheet['totalRowCount']),
                       _columns(sheet['columns'], titles))
            if page == 1:
                version, total, selected = current
                source = sheet.get('source') or {}
                if source:
                    source = {'type': source['type'].lower(), 'id': _number(source['id'])}
            elif current != (version, total, selected):
                raise ValueError('Sheet changed during pagination. Refresh the schedule.')
            if not sheet['rows']:
                raise ValueError('Incomplete Smartsheet response.')
            for raw in sheet['rows']:
                row = _row(raw, selected)
                if (row['rowId'] in ids or row['rowNumber'] != len(rows) + 1 or len(rows) >= total
                        or ('parentId' in row and row['parentId'] not in ids)):
                    raise ValueError('Inconsistent sheet rows or hierarchy. Refresh the schedule.')
                rows.append(row)
                ids.add(row['rowId'])
            if len(rows) == total:
                break
            page += 1
        if _number(get_json(token, f'/sheets/{sheet_id}/version')['version'], 0) != version:
            raise ValueError('Sheet changed during the read. Refresh the schedule.')
        return {
            'sheetId': sheet_id, 'sheetName': sheet['name'], 'permalink': sheet.get('permalink'),
            'version': version, 'source': source, 'availableColumns': selected, 'rows': rows,
            'metadata': {'isSampled': False, 'filtersApplied': None, 'rowsInSheet': total,
                         'rowsActual': len(rows), 'columnsSelected': ', '.join(titles)},
        }
    except (KeyError, AttributeError, TypeError):
        raise ValueError('Invalid Smartsheet schedule response or column mapping.') from None

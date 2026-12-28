"""Set up Smartsheet locally with a masked dialog or a private terminal prompt."""

from argparse import ArgumentParser
import getpass
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlencode, urlsplit
import warnings

from dotenv import set_key

if __package__:
    from . import settings as cfg
    from .smartsheet_api import get_json
else:
    import settings as cfg
    from smartsheet_api import get_json


FALLBACK = 'Run this in your own terminal from the skill folder: uv run scripts/setup.py --terminal'


class PromptUnavailable(Exception):
    pass


def ask(label, secret=False, terminal=False):
    if terminal:
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise PromptUnavailable
        if not secret:
            return input(label + ' ').strip()
        # Abort before getpass can fall back to visible input.
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            try:
                return getpass.getpass(label + ' ').strip()
            except (getpass.GetPassWarning, OSError):
                raise PromptUnavailable from None
    try:
        import tkinter as tk
        from tkinter import simpledialog
    except ImportError:
        raise PromptUnavailable from None
    # A uv virtual environment may look for Tcl/Tk scripts under .venv/lib
    # even though they are installed alongside the base interpreter.
    for name, version in [('tcl', tk.TclVersion), ('tk', tk.TkVersion)]:
        library = Path(sys.base_prefix) / 'lib' / f'{name}{version}'
        if library.is_dir():
            os.environ.setdefault(name.upper() + '_LIBRARY', str(library))
    try:
        root = tk.Tk()
        root.withdraw()
        try:
            answer = simpledialog.askstring('Smartsheet setup', label, parent=root,
                                            show='*' if secret else '')
        finally:
            root.destroy()
    except (tk.TclError, RuntimeError):
        raise PromptUnavailable from None
    if answer is None:
        raise KeyboardInterrupt
    return answer.strip()


def link_path(link):
    url = urlsplit(link)
    if url.scheme != 'https' or url.netloc != 'app.smartsheet.com':
        raise ValueError('Use a Smartsheet US template permalink or numeric ID.')
    path = url.path.rstrip('/')
    if not re.fullmatch(r'/(sheets|templates)/[A-Za-z0-9_-]+', path):
        raise ValueError('Use the individual template permalink or numeric ID.')
    return path


def resolve_template(token, reference, parent):
    # Never send credentials to a pasted URL. Only compare it to API metadata.
    numeric = cfg.template_id(reference) if reference.isdigit() else None
    if numeric and not parent:
        return numeric
    path = None if numeric else link_path(reference)
    match = re.fullmatch(r'(workspace|folder):([1-9][0-9]{0,18})', parent)
    if not match:
        raise ValueError('Specify the direct parent as workspace:123 or folder:123.')
    kind, number = match.groups()
    params = {'childrenResourceTypes': 'sheets,templates'}
    seen = set()
    while True:
        result = get_json(token, f'/{kind}s/{number}/children?' + urlencode(params))
        for item in result['data']:
            if item.get('resourceType') != 'template':
                continue
            if (numeric and item['id'] == numeric) or (path and link_path(item['permalink']) == path):
                return cfg.template_id(str(item['id']))
        key = result.get('lastKey')
        if not key:
            raise ValueError('No matching native template in that workspace or folder.')
        if key in seen:
            raise ValueError('Template lookup returned a repeated page.')
        seen.add(key)
        params['lastKey'] = key


def save_changes(changes):
    # Keep edits together. Cancellation or a failed check leaves the old file intact.
    with TemporaryDirectory(dir=cfg.ENV.parent, prefix='.env.') as folder:
        staged = Path(folder) / '.env'
        source = cfg.ENV if cfg.ENV.exists() else cfg.EXAMPLE
        staged.write_bytes(source.read_bytes())
        staged.chmod(0o600)
        for key, value in changes.items():
            set_key(staged, key, value)
        os.replace(staged, cfg.ENV)


def configure(terminal=False, rotate=False, change_template=False):
    current = cfg.settings()
    changes = {}
    if rotate and cfg.TOKEN in os.environ:
        raise ValueError('Unset SMARTSHEET_ACCESS_TOKEN in the process before rotating a stored token.')
    if change_template and any(k in os.environ for k in (cfg.TEMPLATE, cfg.PARENT)):
        raise ValueError('Unset process-level template settings before changing the file.')
    reference = current[cfg.TEMPLATE]
    parent = current[cfg.PARENT]
    if change_template or not reference:
        reference = ask('Native template ID or Smartsheet link (blank to skip)', terminal=terminal)
        parent = ''
        if reference and not reference.isdigit():
            link_path(reference)
            parent = ask('Direct parent of the template (workspace:123 or folder:123)', terminal=terminal)
        changes.update({cfg.TEMPLATE: reference, cfg.PARENT: parent})
    token = current[cfg.TOKEN]
    if not token or rotate:
        if cfg.TOKEN in os.environ:
            raise ValueError('Unset the empty process token before running setup.')
        token = ask('Smartsheet access token (saved locally in .env)', secret=True, terminal=terminal)
        if not token or not token.isascii() or not token.isprintable() or ' ' in token:
            raise ValueError('Enter a nonempty token without spaces.')
        changes[cfg.TOKEN] = token
    if not changes:
        print('Already configured. Use --rotate-token or --change-template to update.')
        return
    if reference:
        number = resolve_template(token, reference, parent)
        if cfg.TEMPLATE in changes:
            changes[cfg.TEMPLATE] = str(number)
    save_changes(changes)
    print('Saved private settings.' + (' Template verified.' if reference and parent else
                                      ' Access is checked on the first read.'))


def status():
    current = cfg.settings()
    source = 'process' if cfg.TOKEN in os.environ else 'local file'
    print('Token:', 'configured via ' + source if current[cfg.TOKEN] else 'missing')
    print('Native template ID:', cfg.template_id(current[cfg.TEMPLATE]) if current[cfg.TEMPLATE] else 'unset')
    for key in ('EXHIBIT_LAYOUT', 'EXHIBIT_COLORS', 'EXHIBIT_PROJECT'):
        value = current[key]
        print(key, 'ready' if value and (cfg.ROOT / value).is_file() else 'missing')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--terminal', action='store_true', help='Use an interactive terminal without echo')
    parser.add_argument('--status', action='store_true', help='Check configuration offline without revealing the token')
    parser.add_argument('--rotate-token', action='store_true')
    parser.add_argument('--change-template', action='store_true')
    args = parser.parse_args()
    try:
        if args.status:
            status()
        else:
            configure(args.terminal, args.rotate_token, args.change_template)
    except PromptUnavailable:
        if args.terminal:
            parser.exit(1, 'A private interactive terminal with hidden input is required. Nothing saved.\n')
        flags = (' --rotate-token' if args.rotate_token else '') + (' --change-template' if args.change_template else '')
        parser.exit(1, 'Masked dialog unavailable. Nothing saved.\n' + FALLBACK + flags + '\n')
    except (KeyboardInterrupt, EOFError):
        parser.exit(1, '\nSetup cancelled. Nothing saved.\n')
    except ValueError as exc:
        parser.exit(1, f'Check setup: {exc}\n')
    except (KeyError, TypeError, OSError, AttributeError):
        parser.exit(1, 'Check the configuration file, permissions and template access.\n')


if __name__ == '__main__':
    main()

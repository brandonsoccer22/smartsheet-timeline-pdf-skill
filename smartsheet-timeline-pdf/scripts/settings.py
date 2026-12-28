"""Read only the skill's own settings. Never export a stored token to child processes."""

import os
from pathlib import Path
import re

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / '.env'
EXAMPLE = ROOT / '.env.example'
TOKEN = 'SMARTSHEET_ACCESS_TOKEN'
TEMPLATE = 'SMARTSHEET_TEMPLATE_ID'
PARENT = 'SMARTSHEET_TEMPLATE_PARENT'


def settings():
    if ENV.is_symlink() or (ENV.exists() and not ENV.is_file()):
        raise ValueError('Use a regular private .env file in the skill folder.')
    defaults = dotenv_values(EXAMPLE, interpolate=False)
    local = dotenv_values(ENV, interpolate=False) if ENV.exists() else {}
    return {k: os.environ.get(k, local.get(k, v)) or '' for k, v in defaults.items()}


def template_id(value):
    if not re.fullmatch(r'[1-9][0-9]{0,18}', value):
        raise ValueError('Use a numeric native template ID.')
    return int(value)

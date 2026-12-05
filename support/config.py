"""Load local model settings without dependencies or overriding shell settings."""
import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[1] / '.env'
ALLOWED = frozenset({'LLM_API_KEY', 'LLM_BASE_URL', 'LLM_MODEL', 'LLM_EXTRA',
                     'SUPPORT_LLM_ENABLED'})


def load_env():
    """Support KEY=value, optional surrounding quotes, and whole-line comments.

    Values are literal: no shell execution, interpolation, or inline comments.
    Existing environment variables always take precedence, including empty ones.
    """
    try:
        contents = ENV_FILE.read_text(encoding='utf-8-sig')
    except OSError:
        return
    for line in contents.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key, value = key.strip(), value.strip()
        if key not in ALLOWED:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ.setdefault(key, value)

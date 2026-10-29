"""Load gateway configuration from the environment."""

from pathlib import Path
import os
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / '.env')


def setting(name, default=''):
    """Read a configuration value."""
    return os.getenv(name, default)


def configured(value):
    """Check whether a configuration value is usable."""
    value = value.strip().lower()
    return bool(value) and not (value.startswith(
        ('tbd', 'your-', 'change-me')) or 'example.com' in value)


def db_path():
    """Resolve the configured database path."""
    path = Path(setting('SQLITE_PATH', './data/classroom.db'))
    return path if path.is_absolute() else ROOT / path


REDELIVERY_INTERVAL_S = 1.5
MAX_DELIVERIES = 3
COMMAND_TIMEOUT_S = 5
ONLINE_WINDOW_S = 10

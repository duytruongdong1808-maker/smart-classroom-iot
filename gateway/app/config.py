"""Load gateway configuration from the environment."""

from pathlib import Path
import os
from urllib.parse import urlsplit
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


def mqtt_endpoint(host, port):
    """Strip URL paths/schemes; an explicit port wins over an embedded port.

    With an empty explicit port, use the embedded port or MQTT default 1883.
    A URL scheme does not change the MQTT transport or enable TLS.
    """
    host = host.strip()
    parsed = urlsplit(host if '://' in host else '//' + host)
    if not parsed.hostname:
        raise ValueError('MQTT hostname is missing')
    explicit_port = str(port).strip() if port is not None else ''
    return parsed.hostname, int(explicit_port) if explicit_port else (
        parsed.port or 1883)


def db_path():
    """Resolve the configured database path."""
    path = Path(setting('SQLITE_PATH', './data/classroom.db'))
    return path if path.is_absolute() else ROOT / path


REDELIVERY_INTERVAL_S = 1.5
MAX_DELIVERIES = 3
COMMAND_TIMEOUT_S = 5
ONLINE_WINDOW_S = 10

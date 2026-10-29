from pathlib import Path
import os
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / '.env')

def setting(name, default=''):
    return os.getenv(name, default)

def configured(value):
    value = value.strip().lower()
    return bool(value) and not (value.startswith(('tbd', 'your-', 'change-me')) or 'example.com' in value)

def db_path():
    path = Path(setting('SQLITE_PATH', './data/classroom.db'))
    return path if path.is_absolute() else ROOT / path

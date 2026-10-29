import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SQLITE_PATH', str(tmp_path / 'test.db'))
    monkeypatch.setenv('COREIOT_HOST', '')
    monkeypatch.setenv('TB_LOCAL_HOST', '')
    from gateway.app.main import app
    with TestClient(app) as client:
        yield client

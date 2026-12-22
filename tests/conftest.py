"""Shared test setup: every test gets its own throw-away database, so the suite
never touches (or depends on) the real data/app.db."""
import pytest

from backend.services import storage


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", str(tmp_path / "test_app.db"))
    storage._ready_paths.clear()
    yield
    storage._ready_paths.clear()

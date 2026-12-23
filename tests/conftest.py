"""Shared test setup: every test gets its own throw-away database, so the suite
never touches (or depends on) the real data/app.db — and Langfuse tracing is off,
so a real key in backend/.env never sends test runs to Langfuse."""
import pytest

from backend.services import storage, tracing


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", str(tmp_path / "test_app.db"))
    storage._ready_paths.clear()
    yield
    storage._ready_paths.clear()


@pytest.fixture(autouse=True)
def _no_tracing():
    tracing.use_client(None)
    yield
    tracing.use_client(None)

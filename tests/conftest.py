import pytest

from scripts import worker_pools


@pytest.fixture(autouse=True)
def isolated_worker_registry(tmp_path, monkeypatch):
    # Tests should never appear on the controller's live desktop menu.
    monkeypatch.setattr(worker_pools, "DATABASE", tmp_path / "workers.sqlite3")


@pytest.fixture
def research_db(tmp_path, monkeypatch):
    """Isolate direct route tests that bypass the ASGI application lifespan."""
    from scraper.study_ui import auth, research

    monkeypatch.setenv("LDS_STUDY_AUTH_DB", str(tmp_path / "study.sqlite3"))
    auth.initialize()
    with auth.connection() as db:
        db.executemany("INSERT INTO users VALUES (?, ?, X'', X'')", [
            ("admin", "elevated"), ("reader", "normal"),
        ])
    research.initialize()

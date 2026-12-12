import pytest

from scripts import worker_pools


@pytest.fixture(autouse=True)
def isolated_worker_registry(tmp_path, monkeypatch):
    # Tests should never appear on the controller's live desktop menu.
    monkeypatch.setattr(worker_pools, "DATABASE", tmp_path / "workers.sqlite3")

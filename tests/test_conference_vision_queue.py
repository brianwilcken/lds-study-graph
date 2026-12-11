from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from scraper import conference_vision_queue as queue


@pytest.fixture
def plan(tmp_path, monkeypatch):
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"scan")
    manifest = tmp_path / "scans.json"
    manifest.write_text(json.dumps({
        "sample": {
            "status": "saved", "conference": "1897/10", "pdf": pdf.name, "sha1": queue.scan_hash(pdf),
            "catalog_url": "https://example.org/sample", "archive_pdf_url": "https://example.org/sample.pdf",
        },
    }))
    pdf_document = MagicMock()
    pdf_document.return_value.__enter__.return_value = [None] * 3
    monkeypatch.setitem(sys.modules, "pypdfium2", SimpleNamespace(PdfDocument=pdf_document))
    database = tmp_path / "queue.sqlite3"
    assert queue.initialize(database, manifest, None, None, 2) == (2, 3)
    return database, manifest


def test_worker_reclaims_expired_lease_and_exports_checkpoint(plan, tmp_path, monkeypatch):
    database, manifest = plan
    clock = [1000.0]
    monkeypatch.setattr(queue.time, "time", lambda: clock[0])
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = sorted((row["job"] for row in pool.map(lambda name: queue.claim(database, name), ("A", "B"))),
                      key=lambda job: job["first"])
    first, second = jobs
    assert (first["first"], first["last"], second["first"], second["last"]) == (1, 2, 3, 3)
    assert queue.claim(database, "C") == {"job": None, "finished": False}
    clock[0] += queue.LEASE_SECONDS / 2
    assert queue.renew(database, second["id"], second["lease"])
    clock[0] += queue.LEASE_SECONDS / 2 + 1
    new = queue.claim(database, "C")["job"]
    assert (new["id"], new["first"], new["last"]) == (first["id"], 1, 2)
    result = {"document": {"pages": {"1": {}, "2": {}}}, "markdown": "pilot\n"}
    assert not queue.finish(database, first["id"], first["lease"], result, None)
    assert queue.finish(database, new["id"], new["lease"], result, None)
    assert queue.finish(database, new["id"], new["lease"], result, None)

    assert queue.initialize(database, manifest, None, None, 2) == (2, 3)
    with pytest.raises(ValueError, match="different queue plan"):
        queue.initialize(database, manifest, None, None, 1)
    output = tmp_path / "export"
    assert queue.export(database, output) == 1
    assert (output / "sample-pages-1-2.md").read_text() == "pilot\n"
    metadata = json.loads((output / "sample-pages-1-2.provenance.json").read_text())
    assert metadata["revision"] == queue.RECIPE["revision"]
    assert metadata["worker"] == "C"


def test_invalid_page_range_and_terminal_failures(plan):
    database, _ = plan
    for _ in range(queue.MAX_FAILURES * 2):
        job = queue.claim(database, "worker")["job"]
        incomplete = {"document": {"pages": {}}, "markdown": ""}
        with pytest.raises(ValueError, match="expected PDF page numbers"):
            queue.finish(database, job["id"], job["lease"], incomplete, None)
        assert queue.finish(database, job["id"], job["lease"], None, "conversion failed")
        assert queue.finish(database, job["id"], job["lease"], None, "conversion failed")
    with closing(queue.connect(database)) as conn:
        assert [(r["state"], r["failures"]) for r in conn.execute("SELECT * FROM jobs")] == [
            ("failed", queue.MAX_FAILURES), ("failed", queue.MAX_FAILURES),
        ]
    assert queue.claim(database, "worker") == {"job": None, "finished": True}

"""Exercise private uploads against the shared import controller and an isolated account store."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from io import BytesIO
import json
from stat import S_IMODE
from time import monotonic, sleep
from unittest.mock import Mock
from urllib.parse import quote

from fastapi.testclient import TestClient
import pypdfium2
import pytest

from scraper import corpus_queue, html_review, import_dropbox, import_media, import_store, section_recovery
from scraper.import_workers import MediaWorker
from scraper.pipeline_control import PAUSED_FILE, set_paused
from scraper.study_ui import app, auth, imports_api, library, retrieval
from scraper.web_import import WebPage

WRITE = {"X-Study-Request": "1"}
BASE = "/api/library"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("LDS_STUDY_AUTH_DB", str(tmp_path / "accounts.sqlite3"))
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(tmp_path / "central"))
    monkeypatch.setattr(imports_api, "DEFAULT_QUEUE", tmp_path / "queue")
    monkeypatch.setattr(app, "_MODE", "live")
    monkeypatch.setattr(retrieval, "ready_collections", lambda: {"book-of-mormon", "imported"})

    def review(session, endpoint, content):
        return html_review._Review(decisions=[
            {"number": row["number"], "classification": "source_content"} for row in json.loads(content)
        ])

    monkeypatch.setattr(html_review, "_request_review", review)
    monkeypatch.setattr(section_recovery, "_request", lambda *_: section_recovery._Analysis(boundaries=[]))
    monkeypatch.setattr(import_dropbox, "release_graph_model", Mock())
    monkeypatch.setattr(import_dropbox, "open_endpoint", lambda worker: nullcontext("http://test"))
    auth.initialize()
    with auth.connection() as db:
        db.executemany("INSERT INTO users VALUES (?, ?, X'', X'')", [("reader", "normal"), ("admin", "elevated")])


def browser():
    return TestClient(app.app, base_url="https://testserver")


def sign_in(client, user):
    token = user.ljust(43, "0")
    with auth.connection() as db:
        db.execute("INSERT OR REPLACE INTO sessions VALUES (?, ?, unixepoch()+3600)", (auth.token_hash(token), user))
    client.cookies.set(auth.SECURE_COOKIE, token)


def upload(client, name, data):
    return client.post(BASE, content=data, headers=WRITE | {"X-Study-Filename": quote(name)})


def controller():
    workers = [MediaWorker("Jupiter", "192.0.2.1", kind) for kind in ("html", "vision", "speech")]
    return import_dropbox.Controller(import_store.import_root(), imports_api.DEFAULT_QUEUE, workers,
                                     borrow=False, library_db=auth.database_path())


def completed(client, identifier):
    pipeline = controller()
    controls = Mock()
    deadline = monotonic() + 5
    with ThreadPoolExecutor() as executor:
        while monotonic() < deadline:
            pipeline.tick(executor, controls)
            row = client.get(f"{BASE}/{identifier}").json()
            if row["state"] not in ("queued", "preparing"):
                return row
            sleep(0.01)
    pytest.fail(f"Private preparation did not finish: {row}")


def test_identical_manuscripts_separate_even_for_elevated_users(workspace):
    data = b"Private words never sent to the public corpus."
    with browser() as client:
        assert client.get(BASE).status_code == 401
        assert upload(client, "Notes.md", data).status_code == 401
        sign_in(client, "reader")
        response = upload(client, "Notes.md", data)
        assert response.status_code == 202
        first = response.json()
        assert first["state"] == "queued" and not first["duplicate"]
        url = f'{BASE}/{first["id"]}'
        assert client.post(url + "/title", headers=WRITE, json={"title": "  Early draft  "}).json() == {
            "title": "Early draft"}
        ready = completed(client, first["id"])
        assert ready["state"] == "ready" and ready["passages"] == 1
        assert ready["title"] == "Early draft"
        assert client.get(BASE).json() == {"documents": [ready]}
        original = client.get(url + "/source")
        assert original.content == data and original.headers["Cache-Control"] == "no-store"
        assert original.headers["X-Content-Type-Options"] == "nosniff"
        assert client.get(url + "/source", headers={"Range": "bytes=0-6"}).content == b"Private"
        duplicate = upload(client, "Copy.md", data).json()
        assert duplicate["duplicate"] and duplicate["id"] == first["id"] and duplicate["title"] == "Early draft"
        assert client.get("/api/imports").status_code == 403
        assert client.get("/api/workspace").json()["collections"] == {"book-of-mormon": "Book of Mormon"}

        sign_in(client, "admin")
        assert client.get(BASE).json()["documents"] == []
        assert client.get(url).status_code == client.get(url + "/source").status_code == 404
        assert client.post(url + "/title", json={"title": "Take over"}, headers=WRITE).status_code == 404
        second = upload(client, "Notes.md", data).json()
        assert not second["duplicate"] and second["id"] != first["id"]
        other = f'{BASE}/{second["id"]}'
        assert completed(client, second["id"])["title"] is None
        assert client.get(other + "/source").content == data
        assert [item["id"] for item in client.get(BASE).json()["documents"]] == [second["id"]]
        assert client.get("/api/imports").json()["imports"] == []
        assert client.post(f'/api/imports/{first["id"]}/publish', headers=WRITE).status_code == 404
        assert not (imports_api.DEFAULT_QUEUE / "jobs").exists()
        assert not import_store.import_root().exists()
        assert "personal" not in retrieval.COLLECTIONS
        assert client.post("/api/search", headers=WRITE, json={
            "question": "Private words?", "collections": ["personal"]}).status_code == 422
        central = client.post("/api/imports?filename=Notes.md", headers=WRITE, content=data)
        assert central.status_code == 202
        assert len(client.get("/api/imports").json()["imports"]) == 1
        assert client.get(BASE + "/" + central.json()["id"]).status_code == 404
        assert import_store.source_titles(import_store.import_root()) == {}

    with browser() as client:
        sign_in(client, "reader")
        assert client.get(url).json() == ready
        assert client.get(other).status_code == client.get(other + "/source").status_code == 404
        assert client.post(other + "/title", headers=WRITE, json={"title": "Mine"}).status_code == 404
        assert client.post(url + "/title", headers=WRITE, json={"title": ""}).json() == {"title": None}
        assert client.get(url).json()["title"] is None
        for identifier in (first["id"], second["id"]):
            directory = library.root() / identifier
            assert S_IMODE(directory.stat().st_mode) == 0o700
            assert S_IMODE((directory / "original").stat().st_mode) == 0o600
            corpus = json.loads((directory / "prepared.json").read_text())
            doc, = corpus["documents"]
            chunk, = corpus["chunks"]
            assert doc["collection"] == chunk["collection"] == "personal"
            assert doc["id"] == chunk["document_id"] == identifier
            assert chunk["text"] == data.decode()
            assert doc["url"] == chunk["url"] == f"{BASE}/{identifier}/source"
        with auth.connection() as db:
            db.execute("DELETE FROM users WHERE username='reader'")
            db.execute("INSERT INTO users VALUES ('reader','elevated',X'',X'')")
        sign_in(client, "reader")
        assert client.get(BASE).json()["documents"] == []
        assert client.get(url).status_code == client.get(url + "/source").status_code == 404


def test_controller_recovers_original_owner_and_title_after_restart(workspace):
    with browser() as client, ThreadPoolExecutor() as executor:
        sign_in(client, "reader")
        first = upload(client, "Manuscript.txt", b"First").json()
        pipeline = controller()
        pipeline.tick(executor, None)
        pipeline.active[first["id"]].future.result(timeout=3)
        # Simulate controller shutdown before acknowledging the result.
        second = upload(client, "Second.txt", b"Second").json()
        assert [d["state"] for d in client.get(BASE).json()["documents"]] == ["queued", "preparing"]
        title = client.post(f'{BASE}/{first["id"]}/title', headers=WRITE, json={"title": "Saved"})
        assert title.status_code == 200
        sign_in(client, "admin")
        assert client.get(BASE).json()["documents"] == []
    with browser() as client:
        sign_in(client, "reader")
        assert completed(client, first["id"])["title"] == "Saved"
        assert completed(client, second["id"])["state"] == "ready"
        assert len(client.get(BASE).json()["documents"]) == 2


def test_private_html_pdf_audio_and_failure_are_isolated(workspace, monkeypatch):
    vision = Mock(return_value={"1": "Transcribed page."})
    speech = Mock(return_value=[("Spoken words.", 1.0, 3.0)])
    monkeypatch.setattr(import_media, "_ocr_pages", vision)
    monkeypatch.setattr(import_media, "_speech_segments", speech)
    with browser() as client:
        sign_in(client, "reader")
        html = b'<html><head><link rel="canonical" href="https://example.org/"></head><body><p>A note.</p></body></html>'
        doc = upload(client, "Résumé.html", html).json()
        url = f'{BASE}/{doc["id"]}/source'
        assert completed(client, doc["id"])["state"] == "ready"
        response = client.get(url)
        assert response.content == html and response.headers["content-disposition"].startswith("attachment")
        assert response.headers["content-type"] == "application/octet-stream"
        prepared = (library.root() / doc["id"] / "prepared.json").read_text()
        assert url in prepared and "example.org" not in prepared
        blank = BytesIO()
        pdf = pypdfium2.PdfDocument.new()
        pdf.new_page(100, 100)
        pdf.save(blank)
        pdf.close()
        for name, data, state in [("Scan.pdf", blank.getvalue(), "ready"), ("Meeting.mp3", b"Test audio", "ready"),
                                  ("Unreadable.txt", b"\x80\x81", "failed"), ("Plain.txt", b"Notes", "ready")]:
            row = upload(client, name, data).json()
            assert completed(client, row["id"])["state"] == state
            assert client.get(f'{BASE}/{row["id"]}/source').content == data
        vision.assert_called_once()
        speech.assert_called_once()
        assert import_dropbox.release_graph_model.call_count == 2
        for conversion in (vision, speech):
            original, directory = conversion.call_args.args[:2]
            assert original == directory / "original" and directory.parent == library.root()
            chunk, = json.loads((directory / "prepared.json").read_text())["chunks"]
            assert chunk["url"].startswith(f"{BASE}/{directory.name}/source#")
            assert chunk["text"] in ("Spoken words.", "Transcribed page.")
        assert not import_store.import_root().exists()
        assert not imports_api.DEFAULT_QUEUE.exists()


def test_private_upload_validation_and_write_headers(workspace):
    with browser() as client:
        sign_in(client, "reader")
        assert client.post(BASE, headers={"X-Study-Filename": "a.txt"}, content=b"text").status_code == 403
        assert upload(client, "empty.txt", b"").status_code == 422
        assert upload(client, "sample.exe", b"data").status_code == 415
        assert client.get(BASE).json()["documents"] == []
        assert not list(library.root().iterdir())
        row = upload(client, "notes.txt", b"text").json()
        url = f'{BASE}/{row["id"]}/title'
        assert client.post(url, headers=WRITE, json={"title": "a\nb"}).status_code == 422
        assert client.post(url, headers=WRITE, json={"title": "a" * 201}).status_code == 422
        assert client.post(url, json={"title": "blocked"}).status_code == 403


def test_url_import_preserves_private_snapshot_and_final_citation(workspace, monkeypatch):

    url = "https://example.org/faith?lang=eng"
    html = (b'<head><title>Faith &amp; hope</title><link rel="canonical" href="https://elsewhere.example/"></head>'
            b'<main><p>Studying caf\xe9 notes on faith.</p></main>')
    page = WebPage(url, html, "windows-1252")
    monkeypatch.setattr(imports_api, "fetch_page", lambda url, *, allow_files: page)
    with browser() as client:
        def save():
            result = client.post(BASE + "/url", headers=WRITE, json={"url": "https://example.org/start"})
            assert result.status_code == 202
            return result.json()

        sign_in(client, "reader")
        receipt = save()
        path = f'{BASE}/{receipt["id"]}'
        assert receipt["name"] == "faith.html" and receipt["source_url"] == url
        ready = completed(client, receipt["id"])
        assert ready["state"] == "ready" and ready["title"] == "Faith & hope"
        assert client.get(path + "/source").content == html
        prepared = json.loads((library.root() / receipt["id"] / "prepared.json").read_text())
        doc, = prepared["documents"]
        passage, = prepared["chunks"]
        assert passage["source_url"] == doc["source_url"] == url
        assert passage["url"] == doc["url"] == path + "/source"
        assert "café" in passage["text"]
        client.post(path + "/title", headers=WRITE, json={"title": "Private notes"}).raise_for_status()
        duplicate = save()
        assert duplicate["duplicate"] and duplicate["id"] == receipt["id"] and duplicate["title"] == "Private notes"

        sign_in(client, "admin")
        assert client.get(BASE).json()["documents"] == []
        assert client.get(path).status_code == client.get(path + "/source").status_code == 404
        assert client.post(path + "/title", headers=WRITE, json={"title": "Other"}).status_code == 404
        other = save()
        assert not other["duplicate"] and other["id"] != receipt["id"] and not other["title"]
        assert completed(client, other["id"])["state"] == "ready"
        assert client.get("/api/imports").json()["imports"] == []
        assert not import_store.import_root().exists() and not imports_api.DEFAULT_QUEUE.exists()

        sign_in(client, "reader")
        local = upload(client, "faith.html", html).json()
        assert not local["duplicate"] and not local["source_url"]
        page = WebPage("https://example.org/other", html, "windows-1252")
        assert not save()["duplicate"]
        page = WebPage(url, b"<p>New edition.</p>", "utf-8")
        changed = save()
        assert not changed["duplicate"] and changed["id"] != receipt["id"]
        assert completed(client, changed["id"])["state"] == "ready"
        assert client.get(path + "/source").content == html
        assert client.get(path).json()["title"] == "Private notes"


def test_url_import_rejects_inaccessible_sources_and_revoked_sessions(workspace, monkeypatch):
    from scraper.web_import import FetchError, WebPage

    url = BASE + "/url"
    body = {"url": "https://example.org/"}
    with browser() as client:
        assert client.post(url, json=body, headers=WRITE).status_code == 401
        sign_in(client, "reader")
        assert client.post(url, json=body).status_code == 403
        for address in ("file:///tmp/notes", "http://127.0.0.1/", "https://user:pass@example.org/"):
            assert client.post(url, json={"url": address}, headers=WRITE).status_code == 422

        def offline(url, **kwargs):
            raise FetchError("Download failed.")

        monkeypatch.setattr(imports_api, "fetch_page", offline)
        assert client.post(url, json=body, headers=WRITE).status_code == 502

        def revoke(url, **kwargs):
            with auth.connection() as db:
                db.execute("DELETE FROM sessions WHERE username='reader'")
            return WebPage(url, b"<p>Private</p>", "utf-8")

        monkeypatch.setattr(imports_api, "fetch_page", revoke)
        assert client.post(url, json=body, headers=WRITE).status_code == 401
        sign_in(client, "reader")
        assert client.get(BASE).json()["documents"] == []
        assert not list(library.root().iterdir())


def test_existing_upload_survives_url_schema_upgrade(workspace):
    from hashlib import sha256

    data = b"Private manuscript."
    identifier = "b" * 32
    directory = library.root() / identifier
    directory.mkdir(parents=True)
    (directory / "original").write_bytes(data)
    with auth.connection() as db:
        db.execute("""CREATE TABLE library_documents (
            id TEXT PRIMARY KEY, owner TEXT, name TEXT, kind TEXT, title TEXT, sha256 TEXT,
            state TEXT, passages INTEGER, notice TEXT, created_at TEXT, UNIQUE(owner, kind, sha256))""")
        db.execute("""INSERT INTO library_documents VALUES
            (?, 'reader', 'draft.txt', 'text', 'My title', ?, 'preparing', 0, '', '2026-01-02')""",
                   (identifier, sha256(data).hexdigest()))
    with browser() as client:
        sign_in(client, "reader")
        row = completed(client, identifier)
        assert row["state"] == "ready" and row["title"] == "My title" and not row["source_url"]
        assert upload(client, "draft.txt", data).json()["id"] == identifier
        assert client.get(f"{BASE}/{identifier}/source").content == data


def test_direct_link_preserves_original_and_decodes_text_for_preparation(workspace, monkeypatch):

    page = WebPage("https://example.org/download?id=12", b"R\xe9sum\xe9", "windows-1252", ".txt")
    monkeypatch.setattr(imports_api, "fetch_page", lambda url, *, allow_files: page if allow_files else None)
    with browser() as client:
        sign_in(client, "reader")
        receipt = client.post(BASE + "/url", headers=WRITE, json={"url": page.url}).json()
        identifier = receipt["id"]
        assert completed(client, identifier)["name"] == "download.txt"
        source = client.get(f"{BASE}/{identifier}/source")
        assert source.content == page.content and source.text == "Résumé"
        prepared = json.loads((library.root() / identifier / "prepared.json").read_text())
        passage, = prepared["chunks"]
        assert passage["text"] == "Résumé" and passage["source_url"] == page.url


def test_one_controller_reviews_central_and_personal_html_with_separate_checkpoints(workspace, monkeypatch):
    def review(session, endpoint, content):
        return html_review._Review(decisions=[{"number": 1, "classification": "source_content"},
                                             {"number": 2, "classification": "boilerplate"}])

    model = Mock(side_effect=review)
    monkeypatch.setattr(html_review, "_request_review", model)
    data = b"<main><h1>Alma</h1><p>Faith in God.</p><h2>Links</h2><p>Subscribe today.</p></main>"
    with browser() as client, ThreadPoolExecutor() as executor:
        sign_in(client, "reader")
        receipt = upload(client, "Alma.html", data).json()
        private = library.root() / receipt["id"]
        url = BASE + "/" + receipt["id"]
        sign_in(client, "admin")
        client.post("/api/imports?filename=Alma.html", headers=WRITE, content=data).raise_for_status()
        pipeline = controller()
        controls = Mock()
        paused = pipeline.queue / PAUSED_FILE
        paused.parent.mkdir()
        set_paused(paused, True)
        pipeline.tick(executor, controls)
        pipeline.tick(executor, controls)
        assert not pipeline.active
        sign_in(client, "reader")
        assert "paused" in client.get(url).json()["notice"]
        set_paused(paused, False)
        for _ in range(4):
            pipeline.tick(executor, controls)
            assert len(pipeline.active) <= 1
            for work in pipeline.active.values():
                work.future.result(timeout=3)
        assert model.call_count == 2 and controls.finish.call_count == 2
        assert client.get(url).json()["html_review"]["kept"] == 1
        (central, _), = import_store.records(pipeline.root)
        for directory in (central, private):
            assert len(list((directory / "html-review").glob("*.json"))) == 1
        job, = corpus_queue.jobs_in_order(pipeline.queue)
        public_corpus = json.loads((job / "corpus.json").read_text())
        private_corpus = json.loads((private / "prepared.json").read_text())
        assert public_corpus["documents"][0]["collection"] == "imported"
        for corpus in (public_corpus, private_corpus):
            assert [row["text"] for row in corpus["chunks"]] == ["Alma Faith in God."]
        with pytest.raises(ValueError, match="central publication"):
            corpus_queue.enqueue(pipeline.queue, private_corpus)
        sign_in(client, "admin")
        assert len(client.get("/api/imports").json()["imports"]) == 1
        assert receipt["id"] not in client.get("/api/imports").text
        assert receipt["id"] not in (job / "corpus.json").read_text()


def test_failed_review_owner_can_retry_and_rename_during_review(workspace, monkeypatch):
    with browser() as client, ThreadPoolExecutor() as executor:
        sign_in(client, "reader")
        page = WebPage("https://example.org/faith", b"<title>Faith</title><p>A study of faith.</p>", "utf-8")
        monkeypatch.setattr(imports_api, "fetch_page", lambda url, **kwargs: page)
        receipt = client.post(BASE + "/url", json={"url": page.url}, headers=WRITE).json()
        url = f'{BASE}/{receipt["id"]}'
        with monkeypatch.context() as failure:
            failure.setattr(html_review, "_request_review", Mock(side_effect=ValueError("Sensitive worker error")))
            failed = completed(client, receipt["id"])
            assert failed["state"] == "failed" and "Sensitive" not in failed["notice"]
        assert client.get(url + "/source").content == page.content
        sign_in(client, "admin")
        assert client.post(url + "/retry", headers=WRITE).status_code == 404
        sign_in(client, "reader")
        assert client.post(url + "/retry", headers=WRITE).json()["state"] == "queued"
        pipeline = controller()
        controls = Mock()
        pipeline.tick(executor, controls)
        pipeline.active[receipt["id"]].future.result(timeout=3)
        client.post(url + "/title", headers=WRITE, json={"title": "My own title"}).raise_for_status()
        pipeline.tick(executor, controls)
        status = client.get(url).json()
        assert status["state"] == "ready" and status["title"] == "My own title"
        assert client.post(url + "/retry", headers=WRITE).status_code == 409


def test_private_media_reuses_controller_failover_and_worker_reservations(workspace, monkeypatch):
    from scraper.import_workers import WorkerUnavailable

    def connect(worker):
        if worker.host == "Jupiter":
            raise WorkerUnavailable("No speech service")
        return nullcontext("http://test")

    monkeypatch.setattr(import_dropbox, "open_endpoint", connect)
    monkeypatch.setattr(import_media, "_speech_segments", lambda *args: [("Test speech.", 0, 2)])
    with browser() as client, ThreadPoolExecutor() as executor:
        sign_in(client, "reader")
        receipt = upload(client, "recording.wav", b"Test audio").json()
        identifier = receipt["id"]
        pipeline = controller()
        pipeline.workers.append(MediaWorker("Venus", "192.0.2.2", "speech"))
        controls = Mock()
        pipeline.tick(executor, controls)
        first = pipeline.active[identifier]
        assert first.worker.host == "Jupiter"
        with pytest.raises(WorkerUnavailable):
            first.future.result(timeout=3)
        pipeline.tick(executor, controls)
        controls.finish.assert_called_once_with(first.worker.slot)
        assert client.get(f"{BASE}/{identifier}").json()["state"] == "queued"
        pipeline.tick(executor, controls)
        second = pipeline.active[identifier]
        assert second.worker.host == "Venus"
        second.future.result(timeout=3)
        pipeline.tick(executor, controls)
        controls.finish.assert_called_with(second.worker.slot)
        assert not pipeline.active
        assert client.get(f"{BASE}/{identifier}").json()["passages"] == 1
        assert not corpus_queue.jobs_in_order(pipeline.queue)


def test_private_index_uses_shared_watcher_retries_and_skips_detached(workspace, tmp_path, monkeypatch):
    from contextlib import contextmanager
    import os
    from types import SimpleNamespace
    from scraper.index_qdrant import _corpus_passages

    queue = imports_api.DEFAULT_QUEUE
    monkeypatch.setattr(corpus_queue, "PIPELINE_LOCKS", {"embeddings": tmp_path / "embedding.lock"})
    attempts = []

    @contextmanager
    def index(command, **kwargs):
        assert command[3:6] == ["scraper.index_qdrant", "--corpus", str(directory / "prepared.json")]
        assert command[command.index("--pause-file") + 1] == str(queue / PAUSED_FILE)
        assert "--cluster-workers" in command and kwargs["pass_fds"]
        assert kwargs["stdout"].name == str(directory / "embeddings.log")
        revision = command[command.index("--library-revision") + 1]
        point, = _corpus_passages(directory / "prepared.json", revision)
        assert point[1]["source_revision"] == revision and point[1]["document_id"] == directory.name
        attempts.append(point)
        yield SimpleNamespace(pid=os.getpid(), wait=lambda: int(len(attempts) == 1))

    def run(stage="embeddings"):
        return corpus_queue.run_next(queue, stage, library_db=auth.database_path())

    with browser() as client:
        sign_in(client, "reader")
        identifier = upload(client, "Faith.txt", b"Private text").json()["id"]
        url = f"{BASE}/{identifier}"
        directory = library.root() / identifier
        assert not completed(client, identifier)["searchable"]
        with pytest.raises(ValueError):
            list(_corpus_passages(directory / "prepared.json", "wrong revision"))
        monkeypatch.setattr(corpus_queue.subprocess, "Popen", index)
        assert not run("graph")
        set_paused(queue / PAUSED_FILE, True)
        assert not run()
        set_paused(queue / PAUSED_FILE, False)
        assert run() and not run()
        assert client.get(url).json()["state"] == "failed"
        assert client.get("/api/workspace").json()["documents"] == {}
        assert client.post(url + "/retry", headers=WRITE).status_code == 202
        assert run() and attempts[0] == attempts[1] and not run()
        assert client.get(url).json()["searchable"]
        assert client.get("/api/workspace").json()["documents"] == {identifier: "Faith.txt"}
        assert not (queue / "jobs").exists()
        second = upload(client, "More.txt", b"Detach before indexing.").json()["id"]
        completed(client, second)
        with auth.connection() as db:
            db.execute("DELETE FROM users WHERE username='reader'")
            db.execute("INSERT INTO users VALUES ('reader', 'normal', X'', X'')")
        assert not run()
        sign_in(client, "reader")
        assert client.get("/api/workspace").json()["documents"] == {}
        assert client.post("/api/search", headers=WRITE, json={
            "question": "Faith?", "collections": [], "document_ids": [identifier]}).status_code == 404


def test_ask_filters_personal_evidence_before_commentary_and_saves_acquisition(workspace, monkeypatch):
    from scraper.index_qdrant import _corpus_passages
    from scraper.study_ui import commentary

    book = "book-of-mormon"
    central = {"id": "central", "payload": {"collection": book, "title": "Alma", "kind": "scripture",
                                             "text": "Central evidence", "chunk_id": "central"}}
    points = [central, {"id": "restricted", "payload": central["payload"] | {
        "collection": "imported", "text": "Restricted central import"}}]
    prompts = []

    def answer(result, **options):
        prompts.append(commentary._prompt(result))
        return {"model": "gemma4:12b", "explanation": [{"text": "Two sources.", "citations": [
            p["id"] for p in result["passages"]]}], "notice": ""}

    monkeypatch.setattr(commentary, "answer", answer)
    # Return even forbidden hits to exercise the independent result check.
    lookup = Mock(return_value=points)
    monkeypatch.setattr(retrieval, "_retrieve", lookup)
    users = ("reader", "admin")
    ids = {}
    sessions = {}
    with browser() as client:
        for user in users:
            sign_in(client, user)
            identifier = upload(client, user + ".txt", (user + " private words").encode()).json()["id"]
            ids[user] = identifier
            completed(client, identifier)
            assert client.get("/api/workspace").json()["documents"] == {}
            directory = library.root() / identifier
            assert client.post("/api/search", json={"question": "Faith?", "document_ids": [identifier]},
                               headers=WRITE).status_code == 404
            source = json.loads((directory / "prepared.json").read_text())["documents"][0]
            point, = _corpus_passages(directory / "prepared.json", source["source_revision"])
            points.extend([{"id": point[0], "payload": point[1]},
                           {"id": "stale", "payload": point[1] | {"source_revision": "old", "text": "stale"}}])
            (directory / "embeddings.done").touch()
            client.post(f"{BASE}/{identifier}/title", headers=WRITE, json={"title": user + " diary"}).raise_for_status()
        assert not lookup.called
        for user, other in (users, users[::-1]):
            sign_in(client, user)
            mine = ids[user]
            theirs = ids[other]
            catalog = client.get("/api/workspace").json()
            assert catalog["documents"] == {mine: user + " diary"}
            assert ("imported" in catalog["collections"]) == (user == "admin")
            body = {"question": "Faith?", "collections": [book], "document_ids": [mine], "expand": False}
            for path in ("/api/search", "/api/search/stream"):
                bad = client.post(path, json=body | {"document_ids": [mine, theirs]}, headers=WRITE)
                assert bad.status_code == 404 and theirs not in bad.text
                if user == "reader":
                    assert client.post(path, json=body | {"collections": ["imported"]}, headers=WRITE).status_code == 403
            assert client.get("/api/research").json()["sessions"] == []
            response = client.post("/api/search/stream", json=body, headers=WRITE)
            events = [json.loads(line) for line in response.iter_lines()]
            assert events[-1]["type"] == "commentary"
            sessions[user] = events[0]["session_id"]
            passages = events[0]["result"]["passages"]
            assert [row["title"] for row in passages] == ["Alma", user + " diary"]
            assert [e["text"] for e in prompts[-1]["excerpts"]] == ["Central evidence", user + " private words"]
            assert lookup.call_args.args[-1] == [mine]
            assert theirs not in response.text and other + " diary" not in response.text
            assert client.get(passages[1]["url"]).content == (user + " private words").encode()
            assert client.get(f"{BASE}/{theirs}/source").status_code == 404
            assert client.post("/api/search", json=body | {"document_ids": []},
                               headers=WRITE).json()["passages"] == passages[:1]
            private = client.post("/api/search", json=body | {"collections": [], "expand": True,
                                  "follow_other_sources": True}, headers=WRITE).json()
            assert private["passages"] == passages[1:] and not private["graph"]["nodes"]

    with browser() as client:
        for user, other in (users, users[::-1]):
            sign_in(client, user)
            client.post(f"{BASE}/{ids[user]}/title", headers=WRITE, json={"title": "New title"}).raise_for_status()
            saved = client.get("/api/research/" + sessions[user] + "/evidence").json()
            assert saved["acquired_at"] and saved["settings"]["documents"][ids[user]]["title"] == user + " diary"
            private = saved["result"]["passages"][1]
            assert private["title"] == user + " diary" and private["quote"] == user + " private words"
            assert private["id"] in saved["commentary"]["paragraphs"][0]["citations"]
            search = saved["run_record"]["operations"][0]
            assert search["settings"]["document_ids"] == [ids[user]]
            assert search["sources"][1]["source_revision"] == private["source"]["source_revision"]
            assert ids[other] not in json.dumps(saved)
            for suffix in ("", "/evidence", "/record"):
                assert client.get("/api/research/" + sessions[other] + suffix).status_code == 404


def test_private_graph_requires_complete_snapshot_and_active_owner(workspace, monkeypatch, tmp_path):
    from scraper.export_neo4j import export_neo4j
    from scraper.knowledge_graph import _load_corpus_chunks

    with browser() as client, ThreadPoolExecutor() as executor:
        sign_in(client, "reader")
        identifier = upload(client, "Notes.txt", b"Abish taught Clara.").json()["id"]
        url = f"{BASE}/{identifier}"
        directory = library.root() / identifier
        completed(client, identifier)
        snapshot = directory / "prepared.json"
        doc, = json.loads(snapshot.read_text())["documents"]
        revision = doc["source_revision"]
        passage, = _load_corpus_chunks(snapshot, revision)
        with pytest.raises(ValueError):
            _load_corpus_chunks(snapshot, "obsolete")
        (directory / "embeddings.done").touch()
        command = corpus_queue.stage_command(directory, "graph", revision=revision, queue=imports_api.DEFAULT_QUEUE)
        assert command[3] == "scraper.knowledge_graph" and str(snapshot) in command
        graph = corpus_queue.library_graph(directory)
        assert command[command.index("--output-dir") + 1] == str(graph.parent)
        assert command[command.index("--pause-file") + 1] == str(imports_api.DEFAULT_QUEUE / PAUSED_FILE)
        record = client.get(url).json()
        assert record["searchable"] and record["graph"] == "pending"
        assert not library.searchable("reader")[identifier]["graph_ready"]

        marker = directory / "graph.partial"
        marker.touch()
        pipeline = controller()
        pipeline.tick(executor, None)
        assert not pipeline.active and client.get(url).json()["graph"] == "partial"
        sign_in(client, "admin")
        assert client.post(url + "/retry", headers=WRITE).status_code == 404 and marker.exists()
        sign_in(client, "reader")
        assert client.post(url + "/retry", headers=WRITE).status_code == 202 and not marker.exists()
        span = {"chunk_id": passage.id, "start": 0, "end": len(passage.text), "text": passage.text}
        data = json.loads(snapshot.read_text()) | {
            "nodes": [{"id": key, "name": key, "type": "person", "mentions": [span]} for key in ("Abish", "Clara")],
            "edges": [{"source": "Abish", "target": "Clara", "predicate": "taught", "evidence": [span]}],
        }
        import_store.save_json(graph, data)
        cypher = directory / "neo4j-import.cypher"
        with pytest.raises(ValueError, match="library controller"):
            export_neo4j(graph, cypher)
        with pytest.raises(ValueError):
            export_neo4j(graph, cypher, library_revision="other")
        (directory / "graph.done").touch()
        publish = Mock(side_effect=[OSError("offline"), None])
        monkeypatch.setattr(import_dropbox.subprocess, "run", publish)

        def tick_publication():
            pipeline.tick(executor, None)
            task = pipeline.active[identifier]
            assert task.kind == "neo4j"
            task.future.exception(timeout=5)
            pipeline.tick(executor, None)
            return client.get(url).json()

        failed = tick_publication()
        assert failed["graph"] == "failed" and failed["searchable"]
        assert not library.searchable("reader")[identifier]["graph_ready"]
        client.post(url + "/retry", headers=WRITE).raise_for_status()
        assert tick_publication()["graph"] == "ready"
        assert library.searchable("reader")[identifier]["graph_ready"]
        assert not (imports_api.DEFAULT_QUEUE / "jobs").exists()
        script = cypher.read_text()
        assert "SET entity.name" not in script and "CONFERENCE_RELATES_TO" not in script
        assert "mention.entity_name" in script and "evidence.subject_name" in script and revision in script
        assert publish.call_count == 2
        with auth.connection() as db:
            db.execute("DELETE FROM users WHERE username='reader'")
        with pytest.raises(ValueError, match="no longer attached"):
            import_dropbox.upload_graph(identifier, directory, library_revision=revision, library_db=auth.database_path())
        assert publish.call_count == 2


@pytest.mark.parametrize("effort", ["low", "medium"])
def test_shared_entity_is_scoped_before_expansion_ranking_and_history(workspace, monkeypatch, effort):
    from scraper.study_ui import ask_workers, commentary, graph, ranking

    book = "book-of-mormon"
    shared = {"id": "shared", "name": "Abish", "type": "person"}
    manuscripts = {}
    reads = []
    prompts = []

    def read(self, statement, **parameters):
        reads.append(parameters)
        if statement == graph._SEEDS:
            return [{"passage_id": "public", "entities": [shared]}]
        assert statement in (graph._NEIGHBORS, graph._CANDIDATES)
        if parameters["seed_ids"] != ["shared"]:
            return []
        # Include forbidden rows to exercise filtering before the ranker,
        # including a stale revision of the correct document.
        rows = []
        for owner, payload in manuscripts.items():
            for stale in (True, False):
                excerpt = payload if not stale else payload | {"text": "obsolete", "source_revision": "old"}
                row = {"source": shared, "target": {"id": owner, "name": owner + " label", "type": "person"},
                       "relationship_id": owner, "predicate": "taught"}
                if statement == graph._NEIGHBORS:
                    row.update(extra=excerpt, direct_id=None)
                else:
                    row.update(excerpts=[{"direct_id": None, "excerpt": excerpt}])
                rows.append(row)
        return rows

    async def rank(client, url, model, batch):
        prompts.append(batch)
        candidate, = batch["candidates"]
        return [(5, candidate["candidate_id"], [candidate["evidence"][0]["id"]])]

    monkeypatch.setattr(graph.PassageGraph, "_read", read)
    key = library.root().parent / "test-auth"
    key.write_text("neo4j/test")
    monkeypatch.setenv("LDS_STUDY_NEO4J_AUTH_FILE", str(key))
    monkeypatch.setattr(ask_workers, "commentary_models", lambda *args: {"http://test": "gemma4:12b"})
    monkeypatch.setattr(ranking, "rank", rank)
    point = {"id": "public", "payload": {"collection": book, "title": "Alma", "kind": "scripture",
                                        "text": "Abish", "chunk_id": "public"}}
    lookup = Mock(return_value=[point])
    monkeypatch.setattr(retrieval, "_retrieve", lookup)
    with browser() as client:
        for owner in ("reader", "admin"):
            sign_in(client, owner)
            identifier = upload(client, owner + ".txt", (owner + " testimony").encode()).json()["id"]
            completed(client, identifier)
            directory = library.root() / identifier
            record = json.loads((directory / "state.json").read_text())
            for stage in corpus_queue.STAGES:
                (directory / f"{stage}.done").touch()
            import_store.save_json(directory / "state.json", record | {"neo4j": "done"})
            manuscripts[owner] = {"id": identifier, "collection": "personal", "document_id": identifier,
                                  "chunk_id": owner, "kind": "document", "text": owner + " testimony",
                                  "source_revision": record["sha256"], "title": owner + " book"}

        for owner in ("reader", "admin", "reader"):
            sign_in(client, owner)
            other = "reader" if owner == "admin" else "admin"
            mine, theirs = manuscripts[owner], manuscripts[other]
            for cross in (True, False):
                reads.clear()
                prompts.clear()
                body = {"question": "Who did Abish teach?", "collections": [book], "expand": True,
                        "effort": effort, "follow_other_sources": cross}
                result = client.post("/api/search", headers=WRITE, json=body).json()
                assert not result["graph_notice"]
                assert lookup.call_args.args[-1] == []
                expected = {mine["id"]: mine["source_revision"]} if cross else {}
                assert reads and all(call["revisions"] == expected for call in reads)
                assert all(("imported" in call["collections"]) == (cross and owner == "admin") for call in reads)
                assert len(result["graph"]["nodes"]) == 2 + int(cross)
                assert len(result["graph"]["edges"]) == len(result["passages"]) == 1 + int(cross)
                assert bool(prompts) == (cross and effort == "medium")
                saved = client.get("/api/research/" + result["session_id"] + "/evidence").json()
                combined = json.dumps([result, saved, prompts, commentary._prompt(result | {"question": "Abish"})])
                assert all(secret not in combined for secret in (
                    theirs["id"], theirs["text"], other + " label", "obsolete"))
                assert (mine["text"] in combined) == cross
                if cross:
                    assert result["passages"][1]["url"] == f'{BASE}/{mine["id"]}/source'
                    assert result["graph"]["edges"][1]["paths"]


def shared_fixture(client, names):
    """Publish a deterministic passage per test document without live workers."""
    points = {}
    sign_in(client, "reader")
    for name in names:
        text = name + " manuscript"
        identifier = upload(client, name + ".txt", text.encode()).json()["id"]
        completed(client, identifier)
        directory = library.root() / identifier
        state = json.loads((directory / "state.json").read_text())
        for stage in corpus_queue.STAGES:
            (directory / f"{stage}.done").touch()
        import_store.save_json(directory / "state.json", state | {"neo4j": "done"})
        points[identifier] = {"id": name, "payload": {
            "id": name, "collection": "personal", "kind": "document", "title": name, "text": text,
            "document_id": identifier, "chunk_id": name, "source_revision": state["sha256"],
            "reference": name + ", section 1", "start": 0, "end": len(text),
        }}
    return points


def test_read_only_document_grants_and_retained_citations(workspace, monkeypatch):
    from scraper.study_ui import commentary, graph

    prompts = []

    def answer(result, **options):
        prompts.append(commentary._prompt(result))
        return {"model": "gemma4:12b", "explanation": [{"text": "A and B.", "citations": ["A", "B"]}], "notice": ""}

    monkeypatch.setattr(commentary, "answer", answer)
    with browser() as owner, browser() as recipient:
        points = shared_fixture(owner, "ABC")
        a, b, c = points
        url = f"{BASE}/{a}"
        grants = url + "/grants"
        sign_in(recipient, "admin")
        assert recipient.get(url).status_code == 404
        assert owner.post(grants, headers=WRITE, json={"recipient": "reader"}).status_code == 422
        assert owner.post(grants, headers=WRITE, json={"recipient": "missing"}).status_code == 404
        grant = owner.post(grants, headers=WRITE, json={"recipient": " Admin "}).json()
        assert owner.post(grants, headers=WRITE, json={"recipient": "admin"}).json() == grant
        assert owner.get(grants).json()["grants"] == [grant]
        owner.post(f"{BASE}/{b}/grants", headers=WRITE, json={"recipient": "admin"}).raise_for_status()
        revoke = grants + "/" + grant["grant_id"] + "/revoke"
        assert recipient.get(url).json()["shared_by"] == "reader"
        assert recipient.get(grants).status_code == 404
        for path, body in [(grants, {"recipient": "reader"}), (url + "/retry", {}),
                           (url + "/title", {"title": "Changed"}), (revoke, {})]:
            assert recipient.post(path, headers=WRITE, json=body).status_code == 404
        assert recipient.get(f"{BASE}/{c}/source").status_code == 404
        assert {d["id"] for d in recipient.get(BASE).json()["documents"]} == {a, b}
        assert recipient.get("/api/workspace").json()["shared_documents"] == {a: "reader", b: "reader"}

        lookup = Mock(return_value=list(points.values()))
        monkeypatch.setattr(retrieval, "_retrieve", lookup)
        body = {"question": "Compare", "collections": [], "document_ids": [a, b], "expand": False}
        response = recipient.post("/api/search/stream", headers=WRITE, json=body)
        events = [json.loads(line) for line in response.iter_lines()]
        assert events[-1]["type"] == "commentary"
        assert set(lookup.call_args.args[-1]) == {a, b}
        assert "C manuscript" not in response.text + json.dumps(prompts)
        first, second = events[0]["result"]["passages"]
        for passage in (first, second):
            assert recipient.get(passage["url"]).text == passage["quote"]
        evidence = "/api/research/" + events[0]["session_id"] + "/evidence"
        assert owner.get(evidence).status_code == 404

        # Warm the same graph path before withdrawal. Return all neighbors,
        # including C, to exercise filtering at the application boundary.
        key = library.root().parent / "test-auth"
        key.write_text("neo4j/test")
        monkeypatch.setenv("LDS_STUDY_NEO4J_AUTH_FILE", str(key))
        entity = {"id": "shared", "name": "Abish", "type": "person"}
        scopes = []

        def read(self, statement, **params):
            scopes.append(set(params["revisions"]))
            if statement == graph._SEEDS:
                return [{"passage_id": "B", "entities": [entity | {"mention": {"text": "Abish", "start": 0}}]}]
            return [{"source": entity, "target": entity | {"id": key}, "predicate": "taught",
                     "relationship_id": key, "direct_id": None, "extra": points[key]["payload"]} for key in (a, c)]

        monkeypatch.setattr(graph.PassageGraph, "_read", read)
        cross = body | {"document_ids": [b], "expand": True, "follow_other_sources": True}
        before = recipient.post("/api/search", headers=WRITE, json=cross)
        assert scopes == [{a, b}, {a, b}] and "C manuscript" not in before.text
        edges = before.json()["graph"]["edges"]
        assert edges[0]["spans"][0]["passage_id"] == "B"
        assert edges[1]["spans"][0]["source"]["acquisition"]["grant_id"] == grant["grant_id"]
        extra = before.json()["passages"][1]
        assert extra["quote"] == "A manuscript" and extra["source"]["acquisition"]["grant_id"] == grant["grant_id"]
        revoked = owner.post(revoke, headers=WRITE, json={}).json()
        assert owner.get(grants).json() == {"grants": []}
        assert recipient.get(first["url"], headers={"Range": "bytes=0-2"}).status_code == 404
        assert recipient.get(url).status_code == 404
        assert recipient.get(second["url"]).status_code == 200
        assert recipient.get("/api/workspace").json()["shared_documents"] == {b: "reader"}
        for endpoint in ["/api/search", "/api/search/stream"]:
            assert recipient.post(endpoint, headers=WRITE, json=body).status_code == 404
        scopes.clear()
        after = recipient.post("/api/search", headers=WRITE, json=cross)
        assert scopes == [{b}, {b}] and "A manuscript" not in after.text and "B manuscript" in after.text

    with browser() as recipient:
        sign_in(recipient, "admin")
        saved = recipient.get(evidence).json()
        one, two = saved["result"]["passages"]
        assert one["access_revoked"] and not one["url"] and two == second
        assert one["quote"] == first["quote"] and one["source"] == first["source"]
        acquired = one["source"]["acquisition"]
        assert acquired["recipient"] == "admin" and acquired["revision_id"] == saved["revision_id"]
        assert acquired["grant_id"] == grant["grant_id"]
        assert grant["granted_at"] <= acquired["acquired_at"] <= revoked["revoked_at"]
        assert saved["commentary"]["paragraphs"] == [{"text": "A and B.", "citations": ["A", "B"]}]
        assert not saved["commentary"]["unresolved"]
        with auth.connection() as db:
            db.execute("DELETE FROM users WHERE username='admin'")
            db.execute("INSERT INTO users VALUES ('admin', 'normal', X'', X'')")
        sign_in(recipient, "admin")
        assert recipient.get(BASE).json() == {"documents": []}
        assert recipient.get(evidence).status_code == 404


@pytest.mark.parametrize("stage", ["lookup", "graph", "commentary"])
def test_revocation_discards_pending_work_even_after_regrant(workspace, monkeypatch, stage):
    from scraper.study_ui import commentary

    with browser() as owner, browser() as recipient:
        points = shared_fixture(owner, "A")
        identifier, = points
        with auth.connection() as db:
            db.execute("INSERT INTO users VALUES ('guest','normal',X'',X'')")
        sign_in(recipient, "guest")
        path = f"{BASE}/{identifier}/grants"
        share = {"recipient": "guest"}
        initial = owner.post(path, headers=WRITE, json=share).json()
        revoke = path + "/" + initial["grant_id"] + "/revoke"

        def replace_grant():
            owner.post(revoke, headers=WRITE, json={}).raise_for_status()
            new = owner.post(path, headers=WRITE, json=share).json()
            assert new["grant_id"] != initial["grant_id"]

        def lookup(*args):
            if stage == "lookup":
                replace_grant()
            return list(points.values())

        def expand(result, *args):
            replace_grant()
            return result | {"passages": result["passages"] + [{"id": "late", "quote": "Pending neighbor"}]}

        def answer(result, **options):
            if stage == "commentary":
                replace_grant()
            return {"model": "gemma4:12b", "explanation": [{"text": "Pending answer", "citations": ["A"]}]}

        monkeypatch.setattr(retrieval, "_retrieve", lookup)
        monkeypatch.setattr(retrieval, "expand_low", expand)
        monkeypatch.setattr(commentary, "answer", answer)
        response = recipient.post("/api/search/stream", headers=WRITE, json={
            "question": "Compare", "collections": [], "document_ids": [identifier], "expand": stage == "graph"})
        session, = recipient.get("/api/research").json()["sessions"]
        assert session["status"] == "interrupted"
        if stage == "lookup":
            assert response.status_code == 409 and not session["has_evidence"] and "A manuscript" not in response.text
        else:
            assert json.loads(response.text.splitlines()[-1])["type"] == "access_changed"
            saved = recipient.get("/api/research/" + session["session_id"] + "/evidence")
            assert "A manuscript" in saved.text and "Pending" not in response.text + saved.text
        assert owner.post(revoke, headers=WRITE, json={}).status_code == 404
        assert recipient.get(f"{BASE}/{identifier}/source").status_code == 200


@pytest.fixture
def removed_indexes(monkeypatch):
    from scraper.study_ui import deletion

    vectors, graph = Mock(), Mock()
    monkeypatch.setattr(deletion, "_remove_points", vectors)
    monkeypatch.setattr(deletion, "_remove_graph", graph)
    return vectors, graph


def test_delete_one_copy_preserves_both_researchers_citations(workspace, monkeypatch, removed_indexes):
    from scraper.study_ui import commentary

    vectors, graph = removed_indexes
    monkeypatch.setattr(commentary, "answer", lambda *args, **kwargs: {
        "model": "gemma4:12b", "explanation": [{"text": "A finding.", "citations": ["A"]}], "notice": ""})
    entries = {}
    with browser() as client:
        points = shared_fixture(client, "AB")
        a, b = points
        url = f"{BASE}/{a}"
        delete = url + "/delete"
        body = {"question": "Explain A", "collections": [], "document_ids": [a], "expand": False}
        client.post(url + "/grants", headers=WRITE, json={"recipient": "admin"}).raise_for_status()
        for data in ({}, {"confirm": False}, {"confirm": "yes"}):
            assert client.post(delete, headers=WRITE, json=data).status_code == 422
        assert client.post(delete, json={"confirm": True}).status_code == 403
        lookup = Mock(return_value=list(points.values()))
        monkeypatch.setattr(retrieval, "_retrieve", lookup)
        for username in ("reader", "admin"):
            sign_in(client, username)
            response = client.post("/api/search/stream", headers=WRITE, json=body)
            event = json.loads(response.text.splitlines()[0])
            path = "/api/research/" + event["session_id"] + "/evidence"
            entries[username] = path, client.get(path).json()
        assert client.post(delete, headers=WRITE, json={"confirm": True}).status_code == 404
        copy = upload(client, "A.txt", b"A manuscript").json()["id"]
        assert a != copy
        completed(client, copy)
        (library.root() / copy / "embeddings.done").touch()
        assert not vectors.called and not graph.called
        sign_in(client, "reader")
        directory = library.root() / a
        (directory / "retry").touch()
        (directory / "neo4j-import.cypher").write_text("queued")
        assert client.post(delete, headers=WRITE, json={"confirm": True}).json() == {"status": "deleted"}
        assert not directory.exists()
        assert client.post(delete, headers=WRITE, json={"confirm": True}).status_code == 404
        assert client.post(url + "/retry", headers=WRITE).status_code == 404
        assert vectors.call_args.args[-1] == graph.call_args.args[-1] == a
        assert not any(r["id"] == a for _, r in controller().records())
        replacement = upload(client, "A.txt", b"A manuscript").json()["id"]
        assert replacement not in (a, copy)
    with browser() as client:
        for username, other, keep in [("reader", "admin", b), ("admin", "reader", copy)]:
            sign_in(client, username)
            assert client.get(url).status_code == client.get(url + "/source").status_code == 404
            assert client.get(f"{BASE}/{keep}/source").status_code == 200
            assert set(client.get("/api/workspace").json()["documents"]) == {keep}
            assert client.post("/api/search", headers=WRITE, json=body).status_code == 404
            assert client.get(entries[other][0]).status_code == 404
            path, original = entries[username]
            saved = client.get(path).json()
            assert saved["commentary"] == original["commentary"] and saved["commentary"]["paragraphs"]
            passage, = saved["result"]["passages"]
            assert passage == original["result"]["passages"][0] | {"source_deleted": True, "url": ""}
            assert passage["source"]["reference"] == "A, section 1"
        assert lookup.call_count == 2


def test_delete_during_preparation_waits_for_worker_and_resumes_after_restart(workspace, removed_indexes):
    from scraper.study_ui import deletion

    vectors, graph = removed_indexes
    pipeline = controller()
    with browser() as client, ThreadPoolExecutor() as executor:
        sign_in(client, "reader")
        identifier = upload(client, "Notes.txt", b"Private notes").json()["id"]
        directory = library.root() / identifier
        pipeline.tick(executor, None)
        pipeline.active[identifier].future.result(timeout=3)
        url = f"{BASE}/{identifier}"
        response = client.post(url + "/delete", headers=WRITE, json={"confirm": True})
        assert response.status_code == 202 and client.get(url + "/source").status_code == 404
        assert (directory / PAUSED_FILE).exists() and not vectors.called and not graph.called
        pipeline.tick(executor, None)
        assert not pipeline.active and not (directory / "prepared.json").exists()
        graph.side_effect = OSError("unavailable")
        assert not deletion.clean(identifier) and not directory.exists()
        assert client.get(BASE).json() == {"documents": [], "deleting": 1}
        assert not corpus_queue.run_next(pipeline.queue, "embeddings", library_db=auth.database_path())
    graph.side_effect = None
    with browser() as client:
        sign_in(client, "reader")
        for _ in range(100):
            if not client.get(BASE).json().get("deleting"):
                break
            sleep(0.01)
        assert client.get(BASE).json() == {"documents": []}
        assert graph.called and not directory.exists()
        with auth.connection() as db:
            assert db.execute("SELECT completed_at FROM library_deletions WHERE document_id=?",
                              (identifier,)).fetchone()[0]


def test_delete_invalidates_owners_pending_results_and_stale_index_job(workspace, monkeypatch, removed_indexes):
    from scraper.study_ui import deletion

    with browser() as owner, browser() as search:
        points = shared_fixture(owner, "A")
        identifier, = points
        directory = library.root() / identifier
        sign_in(search, "reader")

        def lookup(*args):
            owner.post(f"{BASE}/{identifier}/delete", headers=WRITE, json={"confirm": True}).raise_for_status()
            return list(points.values())

        monkeypatch.setattr(retrieval, "_retrieve", lookup)
        response = search.post("/api/search", headers=WRITE, json={
            "question": "A?", "collections": [], "document_ids": [identifier]})
        assert response.status_code == 409 and "A manuscript" not in response.text
        session, = search.get("/api/research").json()["sessions"]
        assert session["status"] == "interrupted" and not session["has_evidence"]
        monkeypatch.setattr(corpus_queue, "_next_job", lambda *args: (directory, "stale"))
        monkeypatch.setattr(corpus_queue, "PIPELINE_LOCKS", {"embeddings": directory.parent / "test.lock"})
        assert not corpus_queue.run_next(imports_api.DEFAULT_QUEUE, "embeddings", library_db=auth.database_path())
        assert not deletion.clean(identifier) and not directory.exists()


def test_delete_scopes_index_cleanup_and_retries_after_qdrant_outage(workspace, monkeypatch):
    from scraper.study_ui import deletion, graph

    calls = []
    offline = True

    def post(self, url, **options):
        data = options["json"]
        calls.append(url)
        if url == "http://graph":
            assert data["parameters"] == {"id": identifier}
            assert "collection:'personal'" in data["statement"]
            result = {"data": {}}
        else:
            assert data["filter"] == {"must": [
                {"key": "collection", "match": {"value": "personal"}},
                {"key": "document_id", "match": {"value": identifier}},
            ]}
            if offline:
                raise OSError("offline")
            if url.endswith("/count"):
                assert data["exact"] is True
                result = {"result": {"count": 0}}
            else:
                assert url.endswith("/points/delete?wait=true")
                result = {"result": {"status": "completed"}}
        response = Mock()
        response.json.return_value = result
        return response

    monkeypatch.setattr(deletion, "PassageGraph", lambda session: Mock(url="http://graph", auth=None))
    monkeypatch.setattr(graph.requests.Session, "post", post)
    with browser() as client:
        points = shared_fixture(client, "A")
        identifier, = points
        url = f"{BASE}/{identifier}"
        assert not deletion.clean(identifier) and not calls
        assert client.post(url + "/delete", headers=WRITE, json={"confirm": True}).status_code == 202
        assert calls[-1] == "http://graph" and not (library.root() / identifier).exists()
        assert client.get(url).status_code == 404
        offline = False
        assert deletion.clean(identifier)
        assert calls[-2].endswith("/count") and calls[-1] == "http://graph"


def test_deleted_candidate_has_no_discarded_labels_or_locator_in_saved_audit():
    from scraper.study_ui import research

    candidate = {"decision": "omitted", "relationship": ["private name", "visited", "private place"],
                 "evidence": [{"document_id": "gone", "locator": "private heading", "id": "span"}]}
    kept = {"decision": "retained", "relationship": ["other person", "visited", "another place"],
            "evidence": [{"document_id": "other", "locator": "other heading"}]}
    raw = json.dumps({"operations": [{"batches": [{"candidates": [candidate, kept]}]}]})
    record = research._saved_record(raw, {"gone"})
    assert "private" not in json.dumps(record)
    removed, unaffected = record["operations"][0]["batches"][0]["candidates"]
    assert removed["decision"] == "omitted" and removed["evidence"][0]["id"] == "span"
    assert unaffected == kept


def test_passage_location_rechecks_original_grant_during_read(workspace, monkeypatch):
    from scraper.study_ui import locations

    with browser() as owner, browser() as recipient:
        points = shared_fixture(owner, "A")
        identifier, = points
        sign_in(recipient, "admin")
        grants = f"{BASE}/{identifier}/grants"
        grant = owner.post(grants, headers=WRITE, json={"recipient": "admin"}).json()
        monkeypatch.setattr(retrieval, "_retrieve", Mock(return_value=list(points.values())))
        result = recipient.post("/api/search", headers=WRITE, json={
            "question": "Find manuscript", "collections": [], "document_ids": [identifier], "expand": False,
        }).json()
        url = f'/api/research/{result["session_id"]}/passage?passage_id=A'
        lookup = Mock(return_value=points[identifier]["payload"])
        monkeypatch.setattr(locations, "_point", lookup)
        assert recipient.get(url).json()["text"] == "A manuscript"
        assert owner.get(url).status_code == 404

        def revoke(_):
            owner.post(grants + "/" + grant["grant_id"] + "/revoke", headers=WRITE, json={}).raise_for_status()
            return points[identifier]["payload"]

        lookup.side_effect = revoke
        assert recipient.get(url).status_code == 404
        owner.post(grants, headers=WRITE, json={"recipient": "admin"}).raise_for_status()
        assert recipient.get(url).status_code == 404
        assert lookup.call_count == 2


def test_revoked_context_never_enters_saved_research(workspace, monkeypatch):
    from scraper.study_ui import locations

    with browser() as owner, browser() as recipient:
        points = shared_fixture(owner, "A")
        identifier, = points
        payload = points[identifier]["payload"]
        payload["passage_order"] = 1
        sign_in(recipient, "admin")
        grants = f"{BASE}/{identifier}/grants"
        grant = owner.post(grants, headers=WRITE, json={"recipient": "admin"}).json()
        monkeypatch.setattr(retrieval, "_retrieve", Mock(return_value=list(points.values())))
        result = recipient.post("/api/search", headers=WRITE, json={
            "question": "Find manuscript", "collections": [], "document_ids": [identifier], "expand": False,
        }).json()
        url = f'/api/research/{result["session_id"]}'
        point = Mock(return_value=payload)
        monkeypatch.setattr(locations, "_point", point)
        neighbor = payload | {"passage_order": 2, "chunk_id": "B", "text": "Unquoted words"}
        response = {"points": [{"payload": p} for p in (payload, neighbor)]}
        scroll = Mock(return_value=response)
        monkeypatch.setattr(locations, "_read", scroll)
        location = url + "/passage?passage_id=A&window=3"
        assert recipient.get(location).json()["after"][0]["text"] == "Unquoted words"

        def revoke(*args):
            owner.post(grants + "/" + grant["grant_id"] + "/revoke", headers=WRITE, json={}).raise_for_status()
            return response

        scroll.side_effect = revoke
        assert recipient.get(location).status_code == 404
        assert recipient.get(location).status_code == 404
        saved = recipient.get(url + "/evidence")
        assert "Unquoted words" not in saved.text
        passage, = saved.json()["result"]["passages"]
        assert passage["access_revoked"] and passage["quote"] == "A manuscript"
        assert point.call_count == scroll.call_count == 2


def test_delve_private_snapshot_preserves_quote_but_requires_the_original_grant(workspace, monkeypatch):
    with browser() as owner, browser() as recipient:
        points = shared_fixture(owner, "A")
        identifier, = points
        sign_in(recipient, "admin")
        grants = f"{BASE}/{identifier}/grants"
        grant = owner.post(grants, headers=WRITE, json={"recipient": "admin"}).json()
        monkeypatch.setattr(retrieval, "_retrieve", Mock(return_value=list(points.values())))
        result = recipient.post("/api/search", headers=WRITE, json={
            "question": "Find manuscript", "collections": [], "document_ids": [identifier], "expand": False,
        }).json()
        url = f'/api/research/{result["session_id"]}'
        start = {"parent_revision_id": recipient.get(url + "/evidence").json()["revision_id"], "passage_id": "A"}
        branch = recipient.post(url + "/branches", headers=WRITE, json=start).json()
        child = url + "/branches/" + branch["branch_id"]
        assert owner.get(child).status_code == 404
        owner.post(grants + "/" + grant["grant_id"] + "/revoke", headers=WRITE, json={}).raise_for_status()
        owner.post(grants, headers=WRITE, json={"recipient": "admin"}).raise_for_status()
        saved = recipient.get(child).json()
        assert saved["start"]["quote"] == "A manuscript"
        assert saved["start"]["source"]["acquisition"]["grant_id"] == grant["grant_id"]
        assert saved["result"]["passages"][0]["access_revoked"]
        assert recipient.get(url + "/passage?passage_id=A&branch_id=" + branch["branch_id"]).status_code == 404
        assert recipient.post(url + "/branches", headers=WRITE, json=start).status_code == 404
        assert recipient.post(url + "/branches", headers=WRITE, json={
            "parent_revision_id": branch["revision_id"], "parent_id": branch["branch_id"],
            "passage_id": "A"}).status_code == 404


def test_delve_search_filters_and_preserves_only_authorized_private_passages(workspace, monkeypatch):
    with browser() as owner, browser() as recipient:
        points = shared_fixture(owner, "ABC")
        a, b, c = points
        sign_in(recipient, "admin")
        grants = {key: owner.post(f"{BASE}/{key}/grants", headers=WRITE, json={"recipient": "admin"}).json()
                  for key in (a, b)}
        points[a]["payload"]["section_id"] = "chapter"
        monkeypatch.setattr(retrieval, "_retrieve", Mock(return_value=[points[a]]))
        result = recipient.post("/api/search", headers=WRITE, json={
            "question": "Find manuscript", "collections": [], "document_ids": [a, b], "expand": False,
        }).json()
        url = f'/api/research/{result["session_id"]}'
        start = {"parent_revision_id": recipient.get(url + "/evidence").json()["revision_id"], "passage_id": "A"}

        def branch():
            child = recipient.post(url + "/branches", headers=WRITE, json=start).json()
            return url + "/branches/" + child["branch_id"], {"revision_id": child["revision_id"]}

        def revoke(key):
            path = f'{BASE}/{key}/grants/{grants[key]["grant_id"]}/revoke'
            owner.post(path, headers=WRITE, json={}).raise_for_status()

        saved, data = branch()
        blocked, later = branch()
        interrupted, mid = branch()
        revoke(b)
        owner.post(f"{BASE}/{b}/grants", headers=WRITE, json={"recipient": "admin"}).raise_for_status()
        encode = Mock(return_value=([1.0], {"indices": []}, "digest"))
        monkeypatch.setattr(retrieval, "encode_query", encode)
        allowed = points[a]["payload"] | {"chunk_id": "A2", "text": "More from A", "end": 11}
        bad = allowed | {"source_revision": "other", "text": "Wrong edition"}
        query = Mock(return_value=[points[b], points[c], {"id": "other", "payload": bad},
                                   {"id": "new", "payload": allowed}])
        monkeypatch.setattr(retrieval, "query_points", query)
        assert recipient.post(saved + "/search", headers=WRITE, json=data).json()["status"] == "complete"
        assert query.call_count == 2
        for call in query.call_args_list:
            body = call.args[1]
            assert body["using"] == "dense" and "prefetch" not in body
            filters = json.dumps(body["filter"])
            assert a in filters and allowed["source_revision"] in filters
            assert b not in filters and c not in filters
        new = recipient.get(saved).json()["result"]["passages"][-1]
        assert new["quote"] == "More from A" and new["source"]["acquisition"]["grant_id"] == grants[a]["grant_id"]
        assert new["source"]["acquisition"]["revision_id"] == data["revision_id"]
        assert len(recipient.get(saved).json()["search"]["matches"]) == 1

        def withdraw(session, body, **kwargs):
            if "should" in body["filter"]:
                revoke(a)
            return [{"id": "new", "payload": allowed}]

        monkeypatch.setattr(retrieval, "query_points", withdraw)
        assert recipient.post(interrupted + "/search", headers=WRITE, json=mid).status_code == 409
        aborted = recipient.get(interrupted).json()
        assert aborted["status"] == "interrupted" and len(aborted["result"]["passages"]) == 1
        assert recipient.post(blocked + "/search", headers=WRITE, json=later).status_code == 404
        assert encode.call_count == 2
        retained = recipient.get(saved).json()["result"]["passages"][-1]
        assert retained["quote"] == "More from A" and retained["access_revoked"] and not retained["url"]
        assert recipient.post(url + "/branches", headers=WRITE, json={
            "parent_id": saved.split("/")[-1], "parent_revision_id": data["revision_id"],
            "passage_id": new["id"]}).status_code == 404


def test_delve_revocation_during_graph_review_discards_pending_evidence(workspace, monkeypatch):
    from scraper.study_ui import ask_workers, commentary, delve_review, locations

    with browser() as owner, browser() as recipient:
        points = shared_fixture(owner, "AB")
        a, b = points
        sign_in(recipient, "admin")
        grants = {key: owner.post(f"{BASE}/{key}/grants", headers=WRITE, json={"recipient": "admin"}).json()
                  for key in points}
        anchor = points[a]["payload"]
        anchor["section_id"] = "one"
        graph = Mock()
        faith = {"id": "faith", "name": "Faith", "type": "concept"}
        graph.seeds.return_value = [{"passage_id": "A", "entities": [faith]}]
        graph.neighbors.return_value = []
        graph.candidates.return_value = [{
            "source": faith, "target": {"id": "hope", "name": "Hope", "type": "concept"},
            "relationship_id": "r", "predicate": "related_to",
            "excerpts": [{"direct_id": None, "excerpt": points[b]["payload"]}],
        }]
        monkeypatch.setattr(retrieval, "PassageGraph", Mock(return_value=graph))
        monkeypatch.setattr(retrieval, "_retrieve", Mock(return_value=[points[a]]))
        monkeypatch.setattr(locations, "_point", Mock(return_value=anchor))
        monkeypatch.setattr(retrieval, "encode_query", Mock(return_value=([1.0], {"indices": []}, "digest")))
        monkeypatch.setattr(retrieval, "query_points", Mock(return_value=[]))
        monkeypatch.setattr(ask_workers, "commentary_models", lambda *_: {ask_workers.LLM_ENDPOINTS[0]: "gemma4:e4b"})
        monkeypatch.setattr(commentary, "answer", Mock(side_effect=AssertionError("Unexpected commentary")))
        result = recipient.post("/api/search", headers=WRITE, json={
            "question": "Find manuscript", "collections": [], "document_ids": [a],
            "expand": True, "follow_other_sources": True, "effort": "low",
        }).json()
        base = f'/api/research/{result["session_id"]}'
        child = recipient.post(base + "/branches", headers=WRITE, json={
            "parent_revision_id": recipient.get(base + "/evidence").json()["revision_id"], "passage_id": "A"
        }).json()
        path = base + "/branches/" + child["branch_id"]

        async def withdraw(client, url, model, batch):
            assert "B manuscript" in str(batch)
            route = f'{BASE}/{b}/grants/{grants[b]["grant_id"]}/revoke'
            owner.post(route, headers=WRITE, json={}).raise_for_status()
            return [(5, row["candidate_id"], "Relevant") for row in batch["candidates"]]

        monkeypatch.setattr(delve_review, "evaluate", withdraw)
        response = recipient.post(path + "/run", headers=WRITE, json={"revision_id": child["revision_id"]})
        assert response.status_code == 409
        saved = recipient.get(path).json()
        assert saved["status"] == "interrupted" and "B manuscript" not in str(saved)
        assert not recipient.get(path + "/progress").json()["running"]
        commentary.answer.assert_not_called()

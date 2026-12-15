import asyncio
from concurrent.futures import Future, ThreadPoolExecutor
import json
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from scraper import corpus_queue, import_dropbox, import_store
from scraper.build_corpus import _document, _prose_passages
from scraper.import_workers import MediaWorker, workers_for
from scraper.passage_progress import save_count
from scraper.pipeline_control import PAUSED_FILE, RESUME_FILE, set_paused
from scraper.study_ui import imports_api, retrieval
from scraper.web_import import WebPage
from scripts import worker_pools
from scripts.cluster_hosts import WORKERS


def test_import_status_hides_machine_details_without_changing_titles_or_local_diagnostics(tmp_path):
    host, address = WORKERS[0]
    record = {"id": "a" * 64, "name": host + ".md", "state": "waiting_vision", "created": 1,
              "worker": host, "progress": f"Waiting on {host.upper()}", "error": f"Timeout at {address}"}
    path = tmp_path / "records" / record["id"] / "state.json"
    path.parent.mkdir(parents=True)
    import_store.save_json(path, record)
    item, = import_store.public_status(tmp_path, tmp_path / "queue")
    assert item["name"] == record["name"] and "worker" not in item
    assert host.upper() not in item["progress"] and address not in item["error"]
    assert json.loads(path.read_text()) == record


def test_neo4j_export_failure_is_written_to_the_publication_log(tmp_path, monkeypatch):
    def fail(*args):
        raise ValueError("Invalid audio timestamp")

    monkeypatch.setattr(import_dropbox, "export_neo4j", fail)
    with pytest.raises(ValueError, match="Invalid audio timestamp"):
        import_dropbox.upload_graph("job", tmp_path)
    assert (tmp_path / "neo4j.log").read_text() == "ValueError: Invalid audio timestamp\n"


def test_drop_folder_archives_queues_and_imports_after_graph_completion(tmp_path, monkeypatch):
    root = tmp_path / "imports"
    queue = tmp_path / "queue"
    inbox = root / "inbox"
    inbox.mkdir(parents=True)
    source = inbox / "Example.md"
    data = "A passage about Alma and the people he taught."
    source.write_text(data)
    writes = []
    monkeypatch.setattr(import_dropbox, "upload_graph", lambda job, path, **_: writes.append((job, path)))

    controller = import_dropbox.Controller(root, queue, [], borrow=False)
    with ThreadPoolExecutor(max_workers=2) as executor:
        controller.tick(executor, None)
        assert source.exists()
        controller.tick(executor, None)
        assert not source.exists()
        assert len(controller.active) == 1
        next(iter(controller.active.values())).future.result(timeout=3)
        controller.tick(executor, None)

        (directory, record), = import_store.records(root)
        job = queue / "jobs" / record["corpus_job"]
        corpus = json.loads((job / "corpus.json").read_text())
        assert corpus["chunks"][0]["text"] == data
        assert record["state"] == "queued" and record["worker"] == "Jupiter"
        assert (root / record["original"]).read_text() == data
        assert not writes

        corpus_queue.marker(job, "graph", "done").touch()
        paused = job / PAUSED_FILE
        set_paused(paused, True)
        controller.tick(executor, None)
        assert not controller.active
        assert import_store.stage_details(root, record, queue)["neo4j"] == "paused"
        set_paused(paused, False)
        set_paused(queue / PAUSED_FILE, True)
        controller.tick(executor, None)
        assert not controller.active
        (job / RESUME_FILE).touch()
        controller.tick(executor, None)
        next(iter(controller.active.values())).future.result(timeout=3)
        controller.tick(executor, None)
        assert writes == [(job.name, directory)]
        assert import_store.stage_details(root, next(import_store.records(root))[1], queue)["neo4j"] == "done"
        assert next(import_store.records(root))[1]["state"] == "queued"

        corpus_queue.marker(job, "embeddings", "done").touch()
        controller.tick(executor, None)
        assert next(import_store.records(root))[1]["state"] == "complete"

        source.write_text(data)
        controller.tick(executor, None)
        controller.tick(executor, None)
        assert not source.exists()
        assert len(list(import_store.records(root))) == 1
        assert len(list((root / "duplicates").rglob("Example.md"))) == 1
        assert writes == [(job.name, directory)]


def test_media_reservation_waits_for_drain_and_prevents_restore_during_work():
    slot = "http://192.168.68.58"
    with worker_pools.worker_pool("Graph extraction / test", [slot]) as graph:
        assert graph.start(slot, "chunk 1")
        row, = worker_pools.snapshot()
        with worker_pools.worker_pool(worker_pools.MEDIA_POOL, [slot]) as media:
            assert not media.start(slot, "speech", exclusive=True)
            assert worker_pools.toggle(row)
            assert not media.start(slot, "speech", exclusive=True)
            graph.finish(slot)
            assert media.start(slot, "speech", exclusive=True)
            removed = next(row for row in worker_pools.snapshot() if row["title"].startswith("Graph extraction"))
            assert not worker_pools.toggle(removed)
            media.finish(slot)
            assert worker_pools.toggle(removed)
        assert graph.start(slot, "chunk 2")


def test_prepared_batch_is_registered_and_published_once(tmp_path, monkeypatch):
    root = tmp_path / "imports"
    queue = tmp_path / "queue"
    document = _document("Book", "test", "book", "https://example.test/book", "https://example.test/book")
    passages = list(_prose_passages(document, "Chapter 1", document["url"], "Prepared text."))
    job, _ = corpus_queue.enqueue(queue, {"documents": [document], "chunks": passages})
    published = []
    monkeypatch.setattr(import_dropbox, "upload_graph", lambda job_id, _, **options: published.append(job_id))
    controller = import_dropbox.Controller(root, queue, [], borrow=False)
    with ThreadPoolExecutor(max_workers=1) as executor:
        controller.tick(executor, None)
        (item,) = import_store.public_status(root, queue)
        assert item["id"] == job.name
        assert not item["has_original"]
        assert item["stages"]["graph"] == "pending"
        assert item["completed_passages"] == {"graph": 0, "embeddings": 0}
        save_count(corpus_queue.marker(job, "embeddings", "progress"), 1)
        (item,) = import_store.public_status(root, queue)
        assert item["stages"]["embeddings"] == "pending"
        assert item["completed_passages"] == {"graph": 0, "embeddings": 1}
        for stage in corpus_queue.STAGES:
            corpus_queue.marker(job, stage, "done").touch()
        controller.tick(executor, None)
        next(iter(controller.active.values())).future.result(timeout=3)
        for _ in range(3):
            controller.tick(executor, None)
        (item,) = import_store.public_status(root, queue)
        assert item["state"] == "complete"
        assert item["completed_passages"] == {"graph": 1, "embeddings": 1}
        assert published == [job.name]


def test_partial_graph_publishes_only_on_request_and_retry_exposes_new_snapshot(tmp_path, monkeypatch):
    root, queue = tmp_path / "imports", tmp_path / "queue"
    document = _document("Book", "test", "book", "https://example.test/book", "https://example.test/book")
    passages = [passage for index in range(3) for passage in _prose_passages(
        document, f"Chapter {index}", document["url"], f"Prepared passage {index}.")]
    job, _ = corpus_queue.enqueue(queue, {"documents": [document], "chunks": passages})
    monkeypatch.setattr(corpus_queue, "GRAPH_EXPORTS", tmp_path / "graphs")
    monkeypatch.setattr(imports_api, "DEFAULT_QUEUE", queue)
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(root))
    monkeypatch.setattr(imports_api, "watcher_running", lambda _: True)
    set_paused(queue / PAUSED_FILE, True)
    published = []
    monkeypatch.setattr(import_dropbox, "upload_graph", lambda job_id, _, graph_version: published.append(graph_version))
    graph = corpus_queue.graph_export(job.name)
    controller = import_dropbox.Controller(root, queue, [], borrow=False)
    with ThreadPoolExecutor(max_workers=1) as executor:
        for count, marker in ((1, "failed"), (2, "partial")):
            import_store.save_json(graph, {"chunks_processed": count, "chunks_total": len(passages),
                                           "chunks": passages[:count], "failed_chunks": passages[count:]})
            corpus_queue.marker(job, "graph", marker).touch()
            save_count(corpus_queue.marker(job, "graph", "progress"), count)
            controller.tick(executor, None)
            assert not controller.active and len(published) == count - 1
            (item,) = import_store.public_status(root, queue)
            assert item["stages"]["graph"] == "partial" and item["can_publish"]
            assert item["completed_passages"]["graph"] == count
            imports_api.publish_saved_graph(item["id"])
            (item,) = import_store.public_status(root, queue)
            assert item["stages"]["neo4j"] == "publish_queued" and not item["can_publish"]
            controller.tick(executor, None)
            next(iter(controller.active.values())).future.result(timeout=3)
            controller.tick(executor, None)
            controller.tick(executor, None)
            (item,) = import_store.public_status(root, queue)
            assert item["stages"]["neo4j"] == "partial" and not item["can_publish"]
            assert len(published) == count and published[-1] == corpus_queue.graph_export_version(graph)
            with pytest.raises(HTTPException, match="no unpublished partial graph"):
                imports_api.publish_saved_graph(item["id"])
            imports_api.retry(item["id"])
            controller.tick(executor, None)
            assert corpus_queue.stage_status(job, "graph") == "paused"
            assert not controller.active
    assert (queue / PAUSED_FILE).is_file()


def test_pending_vision_handoff_keeps_its_worker_when_audio_arrives(tmp_path):
    saturn = MediaWorker("Saturn", "192.168.68.68", "speech")
    controller = import_dropbox.Controller(tmp_path, tmp_path / "queue", [saturn], borrow=True)
    record = {"id": "audio", "conversion": "speech"}
    with worker_pools.worker_pool(worker_pools.MEDIA_POOL, [saturn.slot]) as controls:
        assert controller._select_media_worker(tmp_path, record, controls, {"Saturn": "scan"}) is None
        assert all(row["task"] is None for row in worker_pools.snapshot())


def test_vision_uses_venus_when_saturn_and_jupiter_are_busy(tmp_path):
    workers = workers_for("vision", [])
    controller = import_dropbox.Controller(tmp_path, tmp_path / "queue", workers, borrow=False)
    record = {"id": "scan", "conversion": "vision"}
    with worker_pools.worker_pool(worker_pools.MEDIA_POOL, [w.slot for w in workers]) as controls:
        for host in ("Saturn", "Jupiter", "Venus"):
            selected = controller._select_media_worker(tmp_path, record, controls, {})
            assert selected.host == host
            controller.active[host] = import_dropbox.Running(Future(), "prepare", selected)
        assert controller._select_media_worker(tmp_path, record, controls, {}) is None


def test_speech_uses_the_first_available_cuda_worker(tmp_path):
    workers = workers_for("speech", [])
    assert [worker.host for worker in workers] == ["Jupiter", "Venus", "Saturn"]
    assert workers_for("speech", ["venus=http://127.0.0.1:18003/v1"])[0].endpoint == "http://127.0.0.1:18003"
    with pytest.raises(ValueError, match="Jupiter, Venus, Saturn"):
        workers_for("speech", ["Pluto=http://127.0.0.1:18003"])

    controller = import_dropbox.Controller(tmp_path, tmp_path / "queue", workers, borrow=False)
    controls = Mock()
    controls.start.side_effect = [False, False, True]
    record = {"id": "audio", "conversion": "speech"}
    selected = controller._select_media_worker(tmp_path, record, controls, {})
    assert selected.host == "Saturn"
    assert [call.args[0] for call in controls.start.call_args_list] == [worker.slot for worker in workers]


def test_paused_queue_clears_an_old_pluto_speech_assignment(tmp_path):
    root, queue = tmp_path / "imports", tmp_path / "queue"
    path = root / "records" / "speech" / "state.json"
    import_store.save_json(path, {"id": "speech", "created": 0, "state": "waiting_speech", "conversion": "speech",
                                  "worker": "Pluto", "progress": "Waiting for the worker to finish its current chunk"})
    set_paused(queue / PAUSED_FILE, True)
    controller = import_dropbox.Controller(root, queue, workers_for("speech", []), borrow=True)
    controller.tick(None, None)
    state = json.loads(path.read_text())
    assert state["state"] == "waiting_speech" and state["worker"] is None and not state["progress"]


def test_streamed_upload_publishes_whole_files(tmp_path, monkeypatch):
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(tmp_path))

    async def receive():
        return {"type": "http.request", "body": b"upload content", "more_body": False}

    request = Request({"type": "http", "headers": []}, receive)
    result = asyncio.run(imports_api.upload(request, "A sample.txt"))
    assert result["name"] == "A sample.txt"
    assert [path.read_bytes() for path in (tmp_path / "inbox").iterdir()] == [b"upload content"]
    (item,) = imports_api.status()["imports"]
    assert item["id"] == result["id"]
    assert item["title"] is None
    renamed = imports_api.title(result["id"], imports_api.SourceTitle(title="  A Talk  "))
    assert renamed["title"] == "A Talk"
    assert imports_api.status()["imports"][0]["title"] == "A Talk"


@pytest.mark.parametrize("complete", [True, False])
def test_saved_html_upload_queues_only_reviewed_sections(tmp_path, monkeypatch, complete):
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(tmp_path))
    html = """<html><head><meta charset="utf-8"><link rel="canonical" href="https://example.org/article"></head>
    <body><header>Site menu</header><main><nav>Navigation</nav>
    <h1>Faith &amp; hope</h1><p>Moroni taught about fa<em>ith</em>.</p>
    <script>discard this script</script><div hidden>Private menu</div>
    <h2>Charity</h2><p>The Savior’s example.</p><h2>Offers</h2><p>Subscribe to our newsletter.</p>
    </main><footer>Site footer</footer></body></html>""".encode()

    async def receive():
        return {"type": "http.request", "body": html, "more_body": False}

    request = Request({"type": "http", "scheme": "http", "path": "/api/imports",
                       "headers": [(b"host", b"localhost:8080")], "client": ("127.0.0.1", 5555)}, receive)
    assert asyncio.run(imports_api.upload(request, "Study.HTM"))["name"] == "Study.HTM"

    decisions = [{"number": 1, "classification": "source_content"},
                 {"number": 2, "classification": "source_content"}]
    if complete:
        decisions.append({"number": 3, "classification": "boilerplate"})
    response = Mock()
    response.json.return_value = {"done": True, "message": {"content": json.dumps({"decisions": decisions})}}
    model = Mock(return_value=response)
    monkeypatch.setattr("scraper.html_review.requests.Session.post", model)

    queue = tmp_path / "queue"
    worker = MediaWorker("Jupiter", "192.168.68.70", "html")
    controller = import_dropbox.Controller(tmp_path, queue, [worker], borrow=False)
    with ThreadPoolExecutor(max_workers=1) as executor, worker_pools.worker_pool(
        worker_pools.MEDIA_POOL, [worker.slot]
    ) as controls:
        controller.tick(executor, controls)
        controller.tick(executor, controls)
        future = next(iter(controller.active.values())).future
        if complete:
            future.result(timeout=3)
        else:
            with pytest.raises(ValueError, match="exactly one decision"):
                future.result(timeout=3)
        controller.tick(executor, controls)

    (directory, record), = import_store.records(tmp_path)
    candidates = json.loads(model.call_args.kwargs["json"]["messages"][1]["content"])
    assert [item["text"] for item in candidates] == ["Faith & hope Moroni taught about faith.",
                                                     "Charity The Savior’s example.",
                                                     "Offers Subscribe to our newsletter."]
    if not complete:
        assert record["state"] == "failed"
        assert not corpus_queue.jobs_in_order(queue)
        return
    corpus = json.loads((queue / "jobs" / record["corpus_job"] / "corpus.json").read_text())
    assert record["state"] == "queued" and record["worker"] == "Jupiter"
    assert record["html_review"] == {"model": "gemma4:26b", "reviewed": 3, "kept": 2}
    assert [row["text"] for row in corpus["chunks"]] == ["Faith & hope Moroni taught about faith.",
                                                        "Charity The Savior’s example."]
    assert [row["reference"] for row in corpus["chunks"]] == ["Study, section Faith & hope", "Study, section Charity"]
    document, = corpus["documents"]
    assert document["source_url"] == "https://example.org/article"
    assert document["url"].endswith(f"/{record['id']}/source")
    assert (tmp_path / record["original"]).read_bytes() == html
    response = imports_api.original(record["id"])
    assert response.media_type == "application/octet-stream"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert controller._prepare(directory, record, worker) == (corpus, record["html_review"])
    model.assert_called_once()


def test_url_import_deduplicates_the_snapshot_and_retains_the_fetched_citation(tmp_path, monkeypatch):
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(tmp_path))
    url = "https://example.org/faith?lang=eng"
    html = (b'<head><link rel="canonical" href="https://other.example/title"></head>'
            b"<main><h1>Faith</h1><p>A lesson on faith and hope.</p></main>")
    fetch = Mock(return_value=WebPage(url, html, "utf-8"))
    monkeypatch.setattr(imports_api, "fetch_page", fetch)
    submitted = imports_api.WebImport(url="https://example.org/start")
    receipt = imports_api.import_url(submitted)
    assert imports_api.import_url(submitted) == receipt
    (directory, record), = import_store.records(tmp_path)
    assert record["id"] == receipt["id"] and record["kind"] == "html"
    assert record["source_url"] == url
    assert (tmp_path / record["original"]).read_bytes() == html
    assert import_store.public_status(tmp_path)[0]["source_url"] == url

    prepared = import_dropbox.prepare(record | {"conversion": "html"}, tmp_path, directory, None, lambda _: None)
    (passage,) = prepared["chunks"]
    (document,) = prepared["documents"]
    assert passage["source_url"] == document["source_url"] == url
    for origin in ("search", "graph"):
        result = retrieval._passage(passage["id"], passage | {"title": document["title"]}, origin,
                                    {record["id"]: "Faith lesson"})
        assert result["url"] == url
        assert result["title"] == "Faith lesson, section Faith"


def test_title_survives_archival_and_can_be_reset_without_changing_passages(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    incoming = inbox / "A sample.txt"
    incoming.write_text("A passage about faith.")
    (pending,) = import_store.public_status(tmp_path)
    assert import_store.rename_source(tmp_path, pending["id"], "First title")
    record = import_store.archive(tmp_path, incoming, import_store.fingerprint(incoming))
    archived = tmp_path / record["original"]
    assert archived.name == "A sample.txt"
    assert import_store.source_titles(tmp_path) == {record["id"]: "First title"}
    record["conversion"] = "text"
    directory = tmp_path / "records" / record["id"]
    corpus = import_dropbox.prepare(record, tmp_path, directory, None, lambda _: None)
    assert import_store.rename_source(tmp_path, pending["id"], "Second title")
    assert import_dropbox.prepare(record, tmp_path, directory, None, lambda _: None) == corpus
    incoming.write_text(archived.read_text())
    import_store.archive(tmp_path, incoming, import_store.fingerprint(incoming))
    assert import_store.source_titles(tmp_path) == {record["id"]: "Second title"}
    assert import_store.rename_source(tmp_path, record["id"], "")
    (item,) = import_store.public_status(tmp_path)
    assert item["title"] is None and item["name"] == "A sample.txt"
    assert archived.read_text() == "A passage about faith."


def test_controls_resume_selected_imports_and_keep_other_pauses(tmp_path, monkeypatch):
    root = tmp_path / "imports"
    queue = tmp_path / "queue"
    document = _document("A source", "test", "book", "https://example.test/book", "https://example.test/book")
    job, _ = corpus_queue.enqueue(queue, {"documents": [document], "chunks": list(
        _prose_passages(document, "Chapter 1", document["url"], "A passage."))})
    other, _ = corpus_queue.enqueue(queue, {"documents": [document], "chunks": list(
        _prose_passages(document, "Chapter 2", document["url"], "A second passage."))})
    import_store.register_prepared_jobs(root, queue)
    monkeypatch.setattr(imports_api, "DEFAULT_QUEUE", queue)
    monkeypatch.setenv("LDS_IMPORT_ROOT", str(root))
    launches = []
    monkeypatch.setattr(imports_api, "ensure_runners", launches.append)
    pause = imports_api.PauseRequest(paused=True)
    resume = imports_api.PauseRequest(paused=False)

    assert imports_api.status()["pipeline"]["state"] == "offline"
    imports_api.control_import(job.name, pause)
    imports_api.control_pipeline(resume)
    assert launches == [root]
    items = {item["id"]: item for item in imports_api.status()["imports"]}
    assert items[job.name]["paused"]
    assert not items[other.name]["paused"]
    imports_api.control_pipeline(pause)
    imports_api.control_import(job.name, resume)
    status = imports_api.status()
    assert status["pipeline"] == {"state": "selected", "paused": True}
    items = {item["id"]: item for item in status["imports"]}
    assert not items[job.name]["paused_by_queue"]
    assert items[job.name]["stages"] == {"graph": "pending", "embeddings": "pending", "neo4j": "pending"}
    assert items[other.name]["paused_by_queue"]
    assert items[other.name]["stages"]["graph"] == "paused"
    assert launches == [root, root]
    imports_api.control_pipeline(pause)
    assert imports_api.status()["pipeline"]["state"] == "paused"
    assert not (job / RESUME_FILE).exists()
    imports_api.control_import(other.name, pause)
    imports_api.control_pipeline(resume)
    items = {item["id"]: item for item in imports_api.status()["imports"]}
    assert items[job.name]["stages"]["graph"] == "pending"
    assert items[other.name]["stages"]["graph"] == "paused"

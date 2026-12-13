import fcntl
import json
import os
from contextlib import contextmanager
from types import SimpleNamespace

from scraper.build_corpus import _document, _prose_passages
from scraper import corpus_queue
from scraper.pipeline_control import PAUSED_EXIT, PAUSED_FILE, RESUME_FILE, PauseFiles, pause_requested, set_paused


def test_identical_corpus_is_queued_once_and_stages_respect_busy_pipeline(tmp_path, monkeypatch):
    source = _document("Title", "test", "book", "https://example.test/book", "https://example.test/book")
    chunks = list(_prose_passages(source, "Chapter 1", source["url"], "A new passage."))
    corpus = {"documents": [source], "chunks": chunks}
    queue = tmp_path / "queue"
    job, added = corpus_queue.enqueue(queue, corpus)
    assert added
    assert corpus_queue.enqueue(queue, corpus) == (job, False)
    assert corpus_queue.jobs_in_order(queue) == [job]

    lock_path = tmp_path / "existing.lock"
    monkeypatch.setattr(corpus_queue, "PIPELINE_LOCKS", {"embeddings": lock_path})
    calls = []

    @contextmanager
    def index(command, **kwargs):
        calls.append(command)
        assert command[3:6] == ["scraper.index_qdrant", "--corpus", str(job / "corpus.json")]
        assert kwargs["pass_fds"]
        assert json.loads((job / "corpus.json").read_text()) == corpus
        yield SimpleNamespace(pid=os.getpid(), wait=lambda: 0)

    monkeypatch.setattr(corpus_queue.subprocess, "Popen", index)
    with lock_path.open("a") as busy:
        fcntl.flock(busy, fcntl.LOCK_EX)
        assert not corpus_queue.run_next(queue, "embeddings")
        assert not calls
    assert corpus_queue.run_next(queue, "embeddings")
    assert corpus_queue.stage_status(job, "embeddings") == "done"
    assert corpus_queue.stage_status(job, "graph") == "pending"
    assert not corpus_queue.run_next(queue, "embeddings")
    assert len(calls) == 1


def test_pausing_one_batch_releases_the_pipeline_for_other_batches(tmp_path, monkeypatch):
    document = _document("Title", "test", "book", "https://example.test/book", "https://example.test/book")
    queue = tmp_path / "queue"
    first, second = [
        corpus_queue.enqueue(queue, {
            "documents": [document],
            "chunks": list(_prose_passages(document, f"Chapter {index}", document["url"], f"Passage {index}.")),
        })[0] for index in (1, 2)
    ]
    monkeypatch.setattr(corpus_queue, "PIPELINE_LOCKS", {"embeddings": tmp_path / "embeddings.lock"})
    first_pause = first / PAUSED_FILE
    all_pause = queue / PAUSED_FILE
    attempts = []

    @contextmanager
    def index(command, **kwargs):
        job = command[5]
        assert command[command.index("--intake-job") + 1] == os.path.dirname(job)
        attempts.append(job)

        def finish():
            if len(attempts) == 1:
                set_paused(first_pause, True)
                assert corpus_queue.stage_status(first, "embeddings") == "pausing"
                return PAUSED_EXIT
            return 0

        yield SimpleNamespace(pid=os.getpid(), wait=finish)

    monkeypatch.setattr(corpus_queue.subprocess, "Popen", index)
    assert corpus_queue.run_next(queue, "embeddings")
    assert corpus_queue.stage_status(first, "embeddings") == "paused"
    assert not corpus_queue.marker(first, "embeddings", "failed").exists()
    assert corpus_queue.run_next(queue, "embeddings")
    assert corpus_queue.stage_status(second, "embeddings") == "done"
    set_paused(all_pause, True)
    set_paused(first_pause, False)
    assert not corpus_queue.run_next(queue, "embeddings")
    assert pause_requested(PauseFiles(intake_job=first))
    (first / RESUME_FILE).touch()
    assert not pause_requested(PauseFiles(intake_job=first))
    assert pause_requested(PauseFiles(intake_job=second))
    assert corpus_queue.run_next(queue, "embeddings")
    assert attempts == [str(job / "corpus.json") for job in (first, second, first)]


def test_graph_runner_classifies_usable_partial_exports(tmp_path, monkeypatch):
    queue = tmp_path / "queue"
    job = queue / "jobs" / "batch"
    job.mkdir(parents=True)
    (job / "corpus.json").write_text("{}")
    monkeypatch.setattr(corpus_queue, "GRAPH_EXPORTS", tmp_path / "graphs")
    monkeypatch.setattr(corpus_queue, "PIPELINE_LOCKS", {"graph": tmp_path / "graph.lock"})
    export = corpus_queue.graph_export(job.name)
    export.parent.mkdir(parents=True)

    @contextmanager
    def extract(command, **kwargs):
        yield SimpleNamespace(pid=os.getpid(), wait=lambda: 0)

    monkeypatch.setattr(corpus_queue.subprocess, "Popen", extract)
    for deferred, expected in (([], "failed"), ([{"chunk_id": "missing"}], "partial")):
        export.write_text(json.dumps({"chunks_processed": 1, "chunks_total": 2,
                                      "chunks": [{"id": "saved"}], "failed_chunks": deferred}))
        assert corpus_queue.run_next(queue, "graph")
        assert corpus_queue.stage_status(job, "graph") == expected
        assert corpus_queue.marker(job, "graph", expected).is_file()
        assert corpus_queue.requeue_stage(job, "graph")

from pathlib import Path
import subprocess
import sys


def test_shutdown_all_preview_protects_the_coordinator():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "scripts/shutdown_cluster.py", "--preview"],
        cwd=root, input="6\n", text=True, capture_output=True, check=True,
    )
    assert "All five inference peers. Jupiter stays on." in result.stdout
    assert result.stdout.splitlines()[-1].endswith("Selected Saturn, Venus, Pluto, Neptune, Callisto.")


def test_coordinator_status_does_not_mask_a_wsl_failure(monkeypatch):
    from scripts import cluster_status

    monkeypatch.setattr(cluster_status, "http_probe", lambda *args, **kwargs: ("No response", {}))
    windows = subprocess.CompletedProcess([], 0, stdout='{"sparse_provider":"DmlExecutionProvider"}\n200')
    monkeypatch.setattr(cluster_status.subprocess, "run", lambda *args, **kwargs: windows)
    assert cluster_status.sparse_status(cluster_status.COORDINATOR[1]) == "Windows only"
    assert cluster_status.sparse_status("192.0.2.1") == "No response"


def test_cluster_status_matches_on_demand_media_assignments():
    from scraper.import_workers import workers_for
    from scripts.cluster_status import media_status

    assert [worker.host for worker in workers_for("vision", [])] == ["Jupiter", "Venus"]
    assert [worker.host for worker in workers_for("speech", [])] == ["Jupiter", "Venus"]
    assert media_status("Saturn", "Online", None, "No response") == "—"
    assert media_status("Venus", "Online", None, "No response") == "OCR/speech on demand"
    assert media_status("Callisto", "Online", None, "No response") == "—"
    assert media_status("Venus", "Online", "vision", "Ready") == "OCR ready"
    assert media_status("Jupiter", "Online", "vision", "No response") == "OCR assigned"
    assert media_status("Venus", "Online", "speech", "No response") == "Speech assigned"
    assert media_status("Venus", "Unavailable", None, "No response") == "Unavailable"


def test_embedding_workers_are_excluded_from_model_discovery_and_imports(monkeypatch, tmp_path):
    import pytest
    from scraper import corpus_queue, knowledge_graph
    from scraper.import_workers import workers_for
    from scraper.study_ui import ask_workers, commentary
    from scripts import cluster_hosts as cluster, evaluate_retrieval

    assert cluster.EMBEDDING_PRIMARY == ("Neptune", "Callisto", "Saturn")
    assert set(cluster.EMBEDDING_FALLBACK) == set(cluster.LLM_HOSTS) == {"Jupiter", "Venus", "Pluto"}
    assert set(evaluate_retrieval.HOSTS) == set(cluster.LLM_HOSTS)
    assert {w.host for w in workers_for("html", [])} == set(cluster.LLM_HOSTS)
    for revision in (None, "personal"):
        command = corpus_queue.stage_command(tmp_path, "graph", revision=revision)
        assert tuple(command[i+1] for i, flag in enumerate(command) if flag == "--ollama-url") == cluster.LLM_ENDPOINTS

    probes = []
    model = "gemma4:26b"

    def installed(url):
        probes.append(url)
        return {model, "gemma4:e4b"}

    monkeypatch.setattr(ask_workers, "_installed_models", installed)
    for preferred in ("http://SATURN:11434", "http://saturn.local.:11434", "http://192.168.68.68:11434",
                      "http://neptune", "http://192.168.68.74"):
        probes.clear()
        assert ask_workers.commentary_models(preferred, model, "gemma4:e4b") == dict.fromkeys(cluster.LLM_ENDPOINTS, model)
        assert sorted(probes) == sorted(cluster.LLM_ENDPOINTS)
        with pytest.raises(ask_workers.AskWorkerUnavailable, match="reserved for embeddings"):
            commentary.generate({}, url=preferred)
        with pytest.raises(ValueError, match="reserved for embeddings"):
            knowledge_graph.build_knowledge_graph([tmp_path / "unused"], tmp_path, ollama_url=preferred)
    for kind in ("html", "vision", "speech"):
        with pytest.raises(ValueError):
            workers_for(kind, ["Saturn=http://localhost:8002"])
        with pytest.raises(ValueError, match="reserved for embeddings"):
            workers_for(kind, ["Jupiter=http://192.168.68.68:8002"])
    custom = "https://inference.example.test"
    assert next(iter(ask_workers.commentary_models(custom, model, None))) == custom

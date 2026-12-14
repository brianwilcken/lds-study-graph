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

    assert [worker.host for worker in workers_for("vision", [])] == ["Jupiter", "Saturn", "Venus"]
    assert [worker.host for worker in workers_for("speech", [])] == ["Jupiter", "Venus", "Saturn"]
    assert media_status("Saturn", "Online", None, "No response") == "OCR/speech on demand"
    assert media_status("Venus", "Online", None, "No response") == "OCR/speech on demand"
    assert media_status("Callisto", "Online", None, "No response") == "—"
    assert media_status("Saturn", "Online", "vision", "Ready") == "OCR ready"
    assert media_status("Jupiter", "Online", "vision", "No response") == "OCR assigned"
    assert media_status("Saturn", "Online", "speech", "No response") == "Speech assigned"
    assert media_status("Saturn", "Unavailable", None, "No response") == "Unavailable"

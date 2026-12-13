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

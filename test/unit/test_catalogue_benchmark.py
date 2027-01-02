"""Exercise the smoke dataset on each supported CI platform."""

import json
import subprocess
import sys
from pathlib import Path


def test_catalogue_smoke_benchmark(capsys):
    result = subprocess.run(
        [sys.executable, "-m", "tools.benchmark_catalogue", "--profile", "smoke"],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["verified"] is True
    assert report["dataset"]["files"] == 128
    with capsys.disabled():
        print("Catalogue smoke timings (seconds)", json.dumps(report["seconds"]), flush=True)

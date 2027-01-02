import json
import os
import subprocess
import sys
from pathlib import Path

RUNNER = Path(__file__).resolve().parents[2] / "tools" / "run_baseline.py"


def test_runner_preserves_explicit_temp_dirs_and_retains_artifacts(tmp_path):
    output = tmp_path / "artifacts"
    output.mkdir()
    sentinel = output / "keep.txt"
    sentinel.write_text("keep")
    case = tmp_path / "test_sample.py"
    case.write_text("""\
import os
from pathlib import Path
import tempfile

def test_temp():
    explicit = Path(os.environ["EXPLICIT_DIR"])
    explicit.mkdir()
    with tempfile.TemporaryDirectory(dir=explicit) as path:
        assert Path(path).parent == explicit
    assert Path(tempfile.gettempdir()) == Path(os.environ["TMPDIR"])
    assert Path.home() == Path(os.environ["HOME"])
""")
    env = os.environ.copy()
    env["EXPLICIT_DIR"] = str(tmp_path / "explicit")
    env["PYTEST_ADDOPTS"] = "--not-a-real-option"
    result = subprocess.run(
        [sys.executable, str(RUNNER), "--output-dir", str(output), "--", str(case)],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    (stage,) = (path for path in output.iterdir() if path.is_dir())
    metadata = json.loads((stage / "environment.json").read_text())
    assert metadata["exit_code"] == 0
    assert metadata["environment"]["TMPDIR"] == str(stage / "temp")
    assert (stage / "junit.xml").is_file()
    assert (stage / "home").is_dir()
    assert sentinel.read_text() == "keep"
    assert (tmp_path / "explicit").is_dir()


def test_runner_creates_unique_stages_and_propagates_failure(tmp_path):
    case = tmp_path / "test_failure.py"
    case.write_text("def test_failure():\n    assert False\n")
    output = tmp_path / "artifacts"
    command = [sys.executable, str(RUNNER), "--output-dir", str(output), "--", str(case)]
    for _ in range(2):
        result = subprocess.run(command, capture_output=True, text=True)
        assert result.returncode == 1, result.stdout + result.stderr
    stages = list(output.iterdir())
    assert len(stages) == 2
    for stage in stages:
        assert (stage / "junit.xml").is_file()
        assert json.loads((stage / "environment.json").read_text())["exit_code"] == 1


def test_runner_rejects_managed_pytest_paths(tmp_path):
    result = subprocess.run(
        [sys.executable, str(RUNNER), "--output-dir", str(tmp_path), "--", "--basetemp=elsewhere"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "managed by the baseline runner" in result.stderr
    assert not list(tmp_path.iterdir())

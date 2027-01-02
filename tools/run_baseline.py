#!/usr/bin/env python3
"""Run the unit baseline in a retained, isolated staging directory.

Usage: python tools/run_baseline.py [--output-dir DIRECTORY] [-- PYTEST_ARGS...]
Without PYTEST_ARGS, runs test/unit. The printed staging directory contains
junit.xml, environment.json, temporary files, and an isolated home directory.
"""

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def run(output_dir: Path, pytest_args: list[str]) -> int:
    output_dir = output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="snappy-baseline-", dir=output_dir))
    home = stage / "home"
    temp = stage / "temp"
    home.mkdir()
    temp.mkdir()
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "USERPROFILE": str(home),
            "APPDATA": str(home / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(home / "AppData" / "Local"),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "TMPDIR": str(temp),
            "TMP": str(temp),
            "TEMP": str(temp),
            "PYTEST_ADDOPTS": "",
        }
    )
    if os.name == "nt":
        drive, tail = os.path.splitdrive(str(home))
        env.update({"HOMEDRIVE": drive, "HOMEPATH": tail})
    for key in ("APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
        Path(env[key]).mkdir(parents=True, exist_ok=True)

    command = [
        sys.executable,
        "-m",
        "pytest",
        "--basetemp",
        str(stage / "pytest-tmp"),
        "--junitxml",
        str(stage / "junit.xml"),
        *(pytest_args or ["test/unit"]),
    ]
    metadata = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "cwd": str(REPO_ROOT),
        "staging_dir": str(stage),
        "command": command,
        "environment": {
            key: env[key]
            for key in (
                "HOME",
                "USERPROFILE",
                "APPDATA",
                "LOCALAPPDATA",
                "XDG_CONFIG_HOME",
                "XDG_CACHE_HOME",
                "XDG_DATA_HOME",
                "TMPDIR",
                "TMP",
                "TEMP",
                "PYTEST_ADDOPTS",
            )
        },
    }
    metadata_path = stage / "environment.json"

    def write_metadata() -> None:
        metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    write_metadata()
    print(f"Baseline artifacts: {stage}", flush=True)
    try:
        result = subprocess.run(command, cwd=REPO_ROOT, env=env, check=False)
        metadata["exit_code"] = result.returncode
        return result.returncode
    finally:
        metadata["finished_utc"] = datetime.now(timezone.utc).isoformat()
        write_metadata()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "temp" / "baselines",
        help="parent directory for retained baseline artifacts",
    )
    parser.add_argument(
        "pytest_args", nargs=argparse.REMAINDER, help="arguments passed to pytest after --"
    )
    args = parser.parse_args(argv)
    pytest_args = args.pytest_args
    if pytest_args and pytest_args[0] == "--":
        pytest_args = pytest_args[1:]
    if any(
        arg == option or arg.startswith(option + "=")
        for arg in pytest_args
        for option in ("--basetemp", "--junitxml", "--junit-xml")
    ):
        parser.error("--basetemp and --junitxml are managed by the baseline runner")
    return run(args.output_dir, pytest_args)


if __name__ == "__main__":
    sys.exit(main())

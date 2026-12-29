"""Headless import and platform selection tests for core update/monitoring services."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from snappy.core.updates import CheckSchedule, GitHubReleaseUpdater, platform_asset_name


def test_updates_and_monitoring_import_without_qt_or_mvc_dependencies():
    repo_root = Path(__file__).resolve().parents[2]
    script = """
import importlib.abc
import pkgutil
import sys
blocked = (
    "PySide6", "PyQt5", "PyQt6", "qfluentwidgets",
    "pylizlib.qt", "pylizlib.qtfw", "snappy.view", "snappy.controller", "snappy.model",
    "snappy.application",
)
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == item or fullname.startswith(item + ".") for item in blocked):
            raise AssertionError(fullname)
        return None
sys.meta_path.insert(0, Block())
import snappy.core.updates as updates
import snappy.core.monitoring as monitoring
update_modules = [m.name for m in pkgutil.walk_packages(updates.__path__, updates.__name__ + ".")]
monitoring_modules = [
    m.name for m in pkgutil.walk_packages(monitoring.__path__, monitoring.__name__ + ".")
]
for name in update_modules + monitoring_modules:
    __import__(name)
assert "snappy.core.updates.releases" in update_modules
assert "snappy.core.updates.installer" in update_modules
assert "snappy.core.monitoring.software" in monitoring_modules
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root)
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=repo_root, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_platform_asset_name_selects_supported_system_architectures():
    assert platform_asset_name("win32", "AMD64") == "snappy-setup.exe"
    assert platform_asset_name("darwin", "arm64") == "snappy-macos-arm64.app.zip"
    assert platform_asset_name("darwin", "x86_64") == "snappy-macos-x86_64.app.zip"
    assert platform_asset_name("linux", "x86_64") == "snappy-linux-x86_64.AppImage"
    assert platform_asset_name("linux", "aarch64") is None
    assert platform_asset_name("freebsd", "x86_64") is None


def test_release_updater_check_and_download_use_mocked_responses(tmp_path, monkeypatch):
    from io import BytesIO

    import snappy.core.updates.releases as releases

    body = b"verified installer bytes"
    digest = hashlib.sha256(body).hexdigest()
    payload = {
        "draft": False,
        "prerelease": False,
        "tag_name": "v1.1.0",
        "name": "Snappy 1.1.0",
        "body": "Release notes",
        "assets": [
            {
                "name": "snappy-setup.exe",
                "state": "uploaded",
                "browser_download_url": (
                    "https://github.com/owner/repo/releases/download/v1.1.0/snappy-setup.exe"
                ),
                "digest": f"sha256:{digest}",
                "size": len(body),
            }
        ],
    }

    class Response:
        def __init__(self, content, url):
            self.content = BytesIO(content)
            self.url = url

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.content.close()

        def read(self, size=-1):
            return self.content.read(size)

        def geturl(self):
            return self.url

    responses = iter(
        [
            Response(
                json.dumps(payload).encode(),
                "https://api.github.com/repos/owner/repo/releases/latest",
            ),
            Response(body, payload["assets"][0]["browser_download_url"]),
        ]
    )
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request, timeout))
        return next(responses)

    monkeypatch.setattr(releases, "urlopen", fake_urlopen)
    updater = GitHubReleaseUpdater(
        "owner", "repo", "1.0.0", "snappy-setup.exe", tmp_path / "cache", user_agent="test"
    )
    update = updater.check()
    destination = updater.download(update)

    assert update.version == "1.1.0"
    assert update.title == "Snappy 1.1.0"
    assert destination.read_bytes() == body
    assert len(calls) == 2
    assert calls[0][1] == 20
    assert calls[1][1] == 60


def test_daily_checks_and_six_hour_retry(tmp_path):
    schedule = CheckSchedule(tmp_path / "schedule", interval_seconds=24 * 60 * 60)
    schedule.record_check(100_000)
    assert not schedule.due(100_000 + 24 * 60 * 60 - 1)
    assert schedule.due(100_000 + 24 * 60 * 60)
    schedule.record_failure(200_000)
    assert not schedule.due(200_000 + 6 * 60 * 60 - 1)
    assert schedule.due(200_000 + 6 * 60 * 60)

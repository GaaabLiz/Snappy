from __future__ import annotations

import importlib.util
from pathlib import Path, PurePosixPath

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = PROJECT_ROOT / ".mk" / "pyinstaller_validation.py"
MODULE_SPEC = importlib.util.spec_from_file_location("pyinstaller_validation", MODULE_PATH)
assert MODULE_SPEC is not None and MODULE_SPEC.loader is not None
pyinstaller_validation = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(pyinstaller_validation)


def _source_root() -> Path:
    return PROJECT_ROOT / "snappy" / "manuals"


def _copy_manual_resources(destination: Path) -> dict[str, bytes]:
    source = _source_root()
    resources = {"SHA256SUMS": (source / "SHA256SUMS").read_bytes()}
    for line in resources["SHA256SUMS"].decode("utf-8").splitlines():
        _digest, _separator, relative_path = line.partition("  ")
        relative = PurePosixPath(relative_path)
        data = (source / relative).read_bytes()
        resources[relative.as_posix()] = data
        target = destination.joinpath(*relative.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "SHA256SUMS").write_bytes(resources["SHA256SUMS"])
    return resources


def _onedir(tmp_path: Path) -> tuple[Path, Path]:
    artifact = tmp_path / "snappy.app"
    manual_root = artifact / "Contents" / "Resources" / "snappy" / "manuals"
    _copy_manual_resources(manual_root)
    return artifact, manual_root


def test_pyinstaller_onedir_manuals_match_source_and_hashes(tmp_path: Path):
    artifact, _manual_root = _onedir(tmp_path)

    result = pyinstaller_validation.verify_pyinstaller_manuals(artifact, kind="onedir")

    assert result["artifact"] == "snappy.app"
    assert result["kind"] == "onedir"
    assert result["hash_files"] == 80
    assert result["manual_bytes"] > 400_000


@pytest.mark.parametrize("problem", ["missing", "changed", "extra", "manifest"])
def test_pyinstaller_onedir_rejects_missing_or_changed_manual_resources(
    tmp_path: Path, problem: str
):
    artifact, manual_root = _onedir(tmp_path)
    topic = manual_root / "en" / "getting-started" / "introduction.md"
    if problem == "missing":
        topic.unlink()
    elif problem == "changed":
        topic.write_text(topic.read_text(encoding="utf-8") + "\nchanged\n", encoding="utf-8")
    elif problem == "extra":
        (manual_root / "unexpected.txt").write_text("extra", encoding="utf-8")
    else:
        (manual_root / "SHA256SUMS").unlink()

    with pytest.raises((FileNotFoundError, ValueError)):
        pyinstaller_validation.verify_pyinstaller_manuals(artifact, kind="onedir")


class _FakeCArchive:
    def __init__(self, resources: dict[str, bytes]):
        self.resources = resources
        self.toc = {f"snappy/manuals/{path}" for path in resources}

    def extract(self, name: str) -> bytes:
        return self.resources[name.removeprefix("snappy/manuals/")]


def _fake_onefile(tmp_path: Path) -> tuple[Path, _FakeCArchive]:
    artifact = tmp_path / "snappy-onefile"
    artifact.write_bytes(b"not-executed test fixture")
    archive = _FakeCArchive(_copy_manual_resources(tmp_path / "source-tree"))
    return artifact, archive


def test_pyinstaller_onefile_manuals_match_source_and_hashes(tmp_path: Path, monkeypatch):
    artifact, archive = _fake_onefile(tmp_path)
    monkeypatch.setattr(pyinstaller_validation, "_open_pyinstaller_archive", lambda _path: archive)

    result = pyinstaller_validation.verify_pyinstaller_manuals(artifact, kind="onefile")

    assert result["kind"] == "onefile"
    assert result["hash_files"] == 80
    assert result["manual_bytes"] > 400_000


@pytest.mark.parametrize("problem", ["missing", "changed"])
def test_pyinstaller_onefile_rejects_missing_or_changed_resources(
    tmp_path: Path, monkeypatch, problem: str
):
    artifact, archive = _fake_onefile(tmp_path)
    topic = "en/getting-started/introduction.md"
    if problem == "missing":
        del archive.resources[topic]
        archive.toc.remove(f"snappy/manuals/{topic}")
    else:
        archive.resources[topic] += b"\nchanged\n"
    monkeypatch.setattr(pyinstaller_validation, "_open_pyinstaller_archive", lambda _path: archive)

    with pytest.raises(ValueError):
        pyinstaller_validation.verify_pyinstaller_manuals(artifact, kind="onefile")


def test_pyinstaller_manual_test_helper_copy_does_not_depend_on_source_init(tmp_path: Path):
    destination = tmp_path / "manuals"
    _copy_manual_resources(destination)

    assert not (destination / "__init__.py").exists()

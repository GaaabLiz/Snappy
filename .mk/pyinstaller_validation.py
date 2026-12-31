"""Validate manual resources embedded in native PyInstaller outputs."""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from snappy.model.manual_artifact import verify_manual_resource_hashes


def _read_manifest(root: Path) -> tuple[bytes, dict[str, str]]:
    manifest_path = root / "SHA256SUMS"
    data = manifest_path.read_bytes()
    rows: dict[str, str] = {}
    for line_number, line in enumerate(data.decode("utf-8").splitlines(), start=1):
        digest, separator, relative_path = line.partition("  ")
        path = PurePosixPath(relative_path)
        if (
            not separator
            or len(digest) != 64
            or not relative_path
            or path.is_absolute()
            or any(part in ("", ".", "..") for part in path.parts)
        ):
            raise ValueError(f"Malformed manual checksum row {line_number} in {manifest_path}")
        normalized = path.as_posix()
        if normalized in rows:
            raise ValueError(f"Duplicate manual checksum path in {manifest_path}: {normalized}")
        rows[normalized] = digest
    return data, rows


def _manual_root_in_onedir(artifact: Path) -> Path:
    if not artifact.is_dir():
        raise ValueError(f"Expected a PyInstaller onedir folder, got {artifact}")
    candidates = [
        path.parent
        for path in artifact.rglob("SHA256SUMS")
        if path.parent.name == "manuals" and path.parent.parent.name == "snappy"
    ]
    if len(candidates) != 1:
        raise FileNotFoundError(
            f"Expected one snappy/manuals/SHA256SUMS inside {artifact}; found {len(candidates)}"
        )
    return candidates[0]


def _tree_files(root: Path) -> set[str]:
    files: set[str] = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink in manual resources: {path}")
        if path.is_file():
            files.add(path.relative_to(root).as_posix())
    return files


def _compare_manual_tree(actual_root: Path, source_root: Path) -> dict[str, Any]:
    source_manifest, source_rows = _read_manifest(source_root)
    verify_manual_resource_hashes(source_root)
    actual_files = _tree_files(actual_root)
    expected_files = set(source_rows)
    if actual_files != expected_files | {"SHA256SUMS"}:
        missing = sorted((expected_files | {"SHA256SUMS"}) - actual_files)
        extra = sorted(actual_files - expected_files - {"SHA256SUMS"})
        raise ValueError(f"PyInstaller manual file set mismatch; missing={missing}, extra={extra}")

    if (actual_root / "SHA256SUMS").read_bytes() != source_manifest:
        raise ValueError("PyInstaller manual checksum manifest differs from the source")
    verify_manual_resource_hashes(actual_root)

    total_bytes = 0
    for relative_path, source_digest in source_rows.items():
        source_data = (source_root / PurePosixPath(relative_path)).read_bytes()
        actual_data = (actual_root / PurePosixPath(relative_path)).read_bytes()
        if hashlib.sha256(source_data).hexdigest() != source_digest:
            raise ValueError(f"Source manual checksum mismatch: {relative_path}")
        if actual_data != source_data:
            raise ValueError(f"PyInstaller manual differs from source: {relative_path}")
        total_bytes += len(actual_data)
    return {"hash_files": len(source_rows), "manual_bytes": total_bytes}


def _open_pyinstaller_archive(artifact: Path):
    try:
        from PyInstaller.archive.readers import CArchiveReader
    except ImportError as error:
        raise RuntimeError("PyInstaller is required to inspect a onefile executable") from error
    return CArchiveReader(str(artifact))


def _verify_onefile(artifact: Path, source_root: Path) -> dict[str, Any]:
    archive = _open_pyinstaller_archive(artifact)
    prefix = "snappy/manuals/"
    archive_paths = {name[len(prefix) :]: name for name in archive.toc if name.startswith(prefix)}
    source_manifest, source_rows = _read_manifest(source_root)
    del source_manifest
    expected_archive_paths = set(source_rows) | {"SHA256SUMS"}
    if set(archive_paths) != expected_archive_paths:
        missing = sorted(expected_archive_paths - set(archive_paths))
        extra = sorted(set(archive_paths) - expected_archive_paths)
        raise ValueError(f"PyInstaller manual archive mismatch; missing={missing}, extra={extra}")

    with tempfile.TemporaryDirectory(prefix="pyinstaller-manual-smoke-") as temp_name:
        manual_root = Path(temp_name) / "snappy" / "manuals"
        manual_root.mkdir(parents=True)
        for relative_path, archive_name in archive_paths.items():
            relative = PurePosixPath(relative_path)
            if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
                raise ValueError(f"Unsafe manual path in PyInstaller archive: {archive_name}")
            destination = manual_root.joinpath(*relative.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(archive.extract(archive_name))
        result = _compare_manual_tree(manual_root, source_root)
    return result


def verify_pyinstaller_manuals(
    artifact: str | Path, *, kind: str, source_root: str | Path | None = None
) -> dict[str, Any]:
    """Require exact source-equal manual resources in a PyInstaller onedir or onefile build."""
    artifact_path = Path(artifact).resolve()
    if not artifact_path.exists():
        raise FileNotFoundError(f"PyInstaller artifact does not exist: {artifact_path}")
    if kind not in {"onedir", "onefile"}:
        raise ValueError(f"Unsupported PyInstaller artifact kind: {kind}")

    if source_root is None:
        source_path = Path(__file__).resolve().parents[1] / "snappy" / "manuals"
    else:
        source_path = Path(source_root).resolve()
    if not source_path.is_dir():
        raise FileNotFoundError(f"Manual source directory does not exist: {source_path}")

    if kind == "onedir":
        manual_root = _manual_root_in_onedir(artifact_path)
        result = _compare_manual_tree(manual_root, source_path)
    else:
        if not artifact_path.is_file():
            raise ValueError(f"Expected a PyInstaller onefile executable, got {artifact_path}")
        result = _verify_onefile(artifact_path, source_path)
    return {"artifact": artifact_path.name, "kind": kind, **result}


__all__ = ["verify_pyinstaller_manuals"]

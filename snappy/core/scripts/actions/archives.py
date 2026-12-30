"""Stage a ZIP and publish its top-level entries to an existing directory."""

import os
import shutil
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp

from pylizlib.core.os.archives.zip import ZipExtractionCancelled
from pylizlib.core.os.archives.zip.validation import validate_zip_archive
from pylizlib.core.os.filesystem.durability import rename_and_sync
from pylizlib.core.os.filesystem.locking import FileLock
from pylizlib.core.os.paths.safety import assert_no_link_components, is_critical_system_path

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions.files import FileActionCancelled
from snappy.core.scripts.recovery.publication import reconcile_published_recovery
from snappy.core.scripts.recovery.tree_publication import (
    capture_destination,
    publish_tree,
)
from snappy.core.snap.storage.archives import extract_zip


@dataclass(frozen=True)
class ZipExtractionResult:
    """Published extraction and any retained originals from replaced entries."""

    directory: Path
    recovery_path: Path | None = None
    recovery_warning: str | None = None


def _check_path(path):
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Use an absolute local path without parent traversal")
    assert_no_link_components(path)


def _check_stop(task):
    if task.is_cancelled:
        raise FileActionCancelled("ZIP extraction cancelled before publication")


def run_zip_extraction(action, working_directory, task, *, protected, locks, publications=None):
    """Publish a validated archive, keeping unrelated top-level entries intact."""
    archive = working_directory / action.archive
    destination = (
        Path(action.custom_directory)
        if action.destination is d.ZipDestination.CUSTOM
        else working_directory
    )
    _check_path(archive)
    _check_path(destination)
    if not action.archive or not archive.is_file():
        raise ValueError("Select an existing ZIP file")
    if is_critical_system_path(destination) or not destination.is_dir():
        raise ValueError("Select an existing, non-system extraction directory")
    destination = destination.resolve(strict=True)
    protected = (
        archive.resolve(strict=True),
        (working_directory / ".snappy-execution").resolve(),
        *(Path(item).resolve() for item in protected),
    )
    if any(destination.is_relative_to(path) for path in protected):
        raise ValueError("The extraction directory is protected")
    lock_key = sha256(os.fsencode(os.path.normcase(str(destination)).casefold())).hexdigest()
    with FileLock(locks / f"zip-{lock_key}.lock"):
        _check_stop(task)
        _check_path(destination)
        stage = Path(mkdtemp(prefix=".snappy-zip-", dir=destination))
        publishing = False
        try:
            extracted = stage / "extracted"
            previous = stage / "previous"
            previous.mkdir()
            entries = []
            for name in sorted(validate_zip_archive(archive).bytes_by_root):
                target = destination / name
                _check_path(target)
                if target == stage or any(
                    path.is_relative_to(target.resolve()) for path in protected
                ):
                    raise ValueError(f"ZIP entry would replace a protected path: {name}")
                exists = target.exists()
                if exists and not action.replace_contents:
                    raise ValueError(f"ZIP extraction conflict: {name} already exists")
                if exists and not (target.is_file() or target.is_dir()):
                    raise ValueError(f"Unsupported existing ZIP target: {name}")
                entries.append((name, capture_destination(target, lambda: _check_stop(task))))
            try:
                extract_zip(archive, extracted, is_cancelled=lambda: task.is_cancelled)
            except ZipExtractionCancelled as error:
                raise FileActionCancelled("ZIP extraction cancelled before publication") from error
            _check_stop(task)
            _check_path(destination)
            if {entry.name for entry in extracted.iterdir()} != {name for name, _ in entries}:
                raise ValueError("ZIP entries changed during extraction")
            if publications is not None:
                for name, _ in entries:
                    publications.retained_source_entries(destination / name)
            publishing = True
            retained = publish_tree(
                stage, "zip", entries, locks, lambda: _check_stop(task), move=rename_and_sync
            )
            previous = retained / "previous" if retained else None
            recovery_path = (
                previous
                if previous is not None and previous.is_dir() and any(previous.iterdir())
                else None
            )
        finally:
            if not publishing:
                shutil.rmtree(stage, ignore_errors=True)
    return ZipExtractionResult(
        destination, recovery_path, reconcile_published_recovery(publications, recovery_path)
    )

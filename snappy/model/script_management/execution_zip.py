"""Stage a ZIP and publish its top-level entries to an existing directory."""

import os
import shutil
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp

from pylizlib.core.os.archives.zip.extraction import extract_zip
from pylizlib.core.os.filesystem.durability import rename_and_sync
from pylizlib.core.os.filesystem.locking import FileLock
from pylizlib.core.os.paths.safety import assert_no_link_components, is_critical_system_path

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_file_action import FileActionCancelled


@dataclass(frozen=True)
class ZipExtractionResult:
    directory: Path


def _check_path(path):
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Use an absolute local path without parent traversal")
    assert_no_link_components(path)


def _check_stop(task):
    if task.is_cancelled:
        raise FileActionCancelled("ZIP extraction cancelled before publication")


def run_zip_extraction(action, working_directory, task, *, protected, locks):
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
        keep_stage = False
        moved = []
        try:
            extracted = stage / "extracted"
            previous = stage / "previous"
            previous.mkdir()
            extract_zip(archive, extracted)
            _check_stop(task)
            _check_path(destination)
            entries = []
            for entry in sorted(extracted.iterdir()):
                target = destination / entry.name
                _check_path(target)
                if target == stage or any(
                    path.is_relative_to(target.resolve()) for path in protected
                ):
                    raise ValueError(f"ZIP entry would replace a protected path: {entry.name}")
                exists = target.exists()
                if exists and not action.replace_contents:
                    raise ValueError(f"ZIP extraction conflict: {entry.name} already exists")
                if exists and not (target.is_file() or target.is_dir()):
                    raise ValueError(f"Unsupported existing ZIP target: {entry.name}")
                entries.append((entry, target, target.stat() if exists else None))
            for entry, target, existing in entries:
                _check_stop(task)
                _check_path(target)
                if existing is not None and not os.path.samestat(target.stat(), existing):
                    raise ValueError(f"ZIP destination changed before publication: {entry.name}")
                identity = entry.stat()
                backup = previous / entry.name
                moved.append((entry, target, backup, identity))
                if existing is not None:
                    rename_and_sync(target, backup, exclusive=True)
                rename_and_sync(entry, target, exclusive=True)
        except BaseException:
            try:
                for entry, target, backup, identity in reversed(moved):
                    _check_path(target)
                    if target.exists() and os.path.samestat(target.stat(), identity):
                        rename_and_sync(target, entry, exclusive=True)
                    if backup.exists():
                        rename_and_sync(backup, target, exclusive=True)
            except Exception as error:
                keep_stage = True
                raise OSError(
                    f"Could not roll back ZIP extraction. Recovery files: {stage}"
                ) from error
            raise
        finally:
            if not keep_stage:
                shutil.rmtree(stage, ignore_errors=True)
    return ZipExtractionResult(destination)

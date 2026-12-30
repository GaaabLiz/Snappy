"""Compatibility imports for ZIP mechanisms independent of snapshot formats."""

import os
import shutil as shutil
from pathlib import Path
from zipfile import ZipFile

from pylizlib.core.os.archives.zip.publication import (
    write_verified_zip_exclusive as _write_verified_zip_exclusive,
)
from pylizlib.core.os.filesystem.capacity import ensure_required_space as _ensure_required_space

__all__ = [
    "ZipArchivePreflight",
    "write_verified_zip",
    "extract_zip",
    "validate_zip_archive",
    "_write_verified_zip_exclusive",
    "_ensure_required_space",
]

from pylizlib.core.os.archives.zip.extraction import extract_zip as _extract_zip
from pylizlib.core.os.archives.zip.publication import write_verified_zip as write_verified_zip
from pylizlib.core.os.archives.zip.validation import ZipArchivePreflight as ZipArchivePreflight
from pylizlib.core.os.archives.zip.validation import validate_zip_archive as validate_zip_archive


def extract_zip(zip_path: Path, destination: Path, **options) -> None:
    """Extract privately and restore ordinary POSIX permissions from a ZIP."""
    destination = Path(destination)
    destination.mkdir(parents=True, mode=0o700, exist_ok=True)
    _extract_zip(zip_path, destination, **options)
    if os.name != "posix":
        return
    modes = {}
    with ZipFile(zip_path) as archive:
        for member in archive.infolist():
            path = destination / member.filename
            for parent in path.parents:
                if parent == destination:
                    break
                modes.setdefault(parent, 0o700)
            mode = (member.external_attr >> 16) & 0o777
            fallback = 0o700 if member.is_dir() else 0o600
            modes[path] = mode if member.create_system == 3 and mode else fallback
    for path in sorted(modes, key=lambda member: len(member.parts), reverse=True):
        path.chmod(modes[path], follow_symlinks=False)

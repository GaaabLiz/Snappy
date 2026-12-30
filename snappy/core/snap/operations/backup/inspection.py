"""Identify backup format and precedence without extracting archive contents."""

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

from pylizlib.core.log.pylizLogger import logger

from snappy.core.snap.domain import SnapshotBackupInfo
from snappy.core.snap.storage.archives.manifest import (
    BACKUP_MANIFEST_NAME,
    ArchivedAssociation,
    parse_backup_manifest,
)
from snappy.core.snap.storage.layout import reject_previous_archive


@dataclass(frozen=True)
class _ArchiveMetadata:
    """Validated contents of a Snappy backup manifest."""

    info: SnapshotBackupInfo
    associations: tuple[ArchivedAssociation, ...]
    os_created: str
    manifest_name: str = BACKUP_MANIFEST_NAME


class BackupArchiveInspector:
    """Read the embedded Snappy manifest before extraction."""

    def read(self, backup_zip_path: Path) -> _ArchiveMetadata:
        """Read a Snappy backup without inferring identity from its filename."""
        try:
            with zipfile.ZipFile(backup_zip_path, "r") as archive:
                return self.read_open(archive, backup_zip_path)
        except zipfile.BadZipFile as error:
            raise ValueError(f"Invalid backup ZIP: {backup_zip_path}") from error

    def read_open(self, archive: zipfile.ZipFile, backup_zip_path: Path) -> _ArchiveMetadata:
        """Read metadata from the same open archive used by the caller."""
        names = archive.namelist()
        reject_previous_archive(names)
        if BACKUP_MANIFEST_NAME not in names:
            raise ValueError("Unsupported backup: missing Snappy backup manifest.")
        result = self._read_modern_manifest(archive, backup_zip_path, names)
        logger.debug("Read backup metadata archive=%s format=modern", backup_zip_path)
        return result

    def _read_modern_manifest(
        self, archive: zipfile.ZipFile, backup_zip_path: Path, names: list[str]
    ) -> _ArchiveMetadata:
        """Decode the modern identity while retaining format-specific validation.

        Args:
            archive (zipfile.ZipFile): Open ZIP object owned and closed by the surrounding
                inspection context.
            backup_zip_path (Path): Backup archive path; identity comes from the manifest.
            names (list[str]): Archive member-name list already read from the open ZIP.

        Returns:
            _ArchiveMetadata: Archive metadata containing the unified manifest's authoritative ID,
            type, origin and
                associations.

        Raises:
            ValueError: A value, path, resource limit or metadata field violates the validation
            rules described above.
        """
        if names.count(BACKUP_MANIFEST_NAME) != 1:
            raise ValueError("Snapshot backup archive contains duplicate backup manifests.")
        manifest_data = self._read_json_member(
            archive, BACKUP_MANIFEST_NAME, "Snapshot backup manifest"
        )
        manifest = parse_backup_manifest(manifest_data)
        info = SnapshotBackupInfo(
            backup_zip_path,
            backup_zip_path.name,
            manifest.snapshot_id,
            manifest.backup_type,
            manifest.prefix,
            manifest.created_at,
            manifest.is_export,
        )
        return _ArchiveMetadata(info, manifest.associations, manifest.os_created)

    @staticmethod
    def _read_json_member(archive: zipfile.ZipFile, member: str, label: str) -> object:
        """Decode one UTF-8 JSON member, preserving the original error category.

        Args:
            archive (zipfile.ZipFile): Open archive owned by the inspection context.
            member (str): Already-recognized metadata member name.
            label (str): Format-specific prefix for a malformed-content error.

        Returns:
            object: Decoded JSON value; each format validates its own schema.

        Raises:
            ValueError: If UTF-8 decoding or JSON parsing fails, with its cause chained.
            OSError: If reading the member fails.
        """
        try:
            return json.loads(archive.read(member).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError(f"{label} is invalid: {error}") from error

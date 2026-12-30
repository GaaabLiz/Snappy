"""Back up and remove copies tracked by the installation registry."""

import hashlib
import stat
from collections.abc import Collection
from pathlib import Path

from pylizlib.core.log.pylizLogger import logger
from pylizlib.core.os.filesystem.tree import is_link_or_junction

from snappy.core.snap.domain import SnapDirAssociation
from snappy.core.snap.operations.removal.plan import RemovalPaths
from snappy.core.snap.storage.client_state import client_state_root
from snappy.core.snap.storage.context import SnapshotStorage
from snappy.core.snap.storage.coordination import coordinated
from snappy.core.snap.storage.destinations import (
    validate_backup_separation,
    validate_destructive_destinations,
)
from snappy.core.snap.storage.install_registry import InstalledCopy, InstalledCopyRegistry
from snappy.core.snap.storage.transactions import recover_storage_transactions


class InstalledCopyRemover:
    """Remove local copies according to their persisted installation records.

    Attributes:
        storage (SnapshotStorage): Snapshot, catalogue and backup settings for the removal.
    """

    def __init__(self, storage: SnapshotStorage):
        """Bind the snapshot whose registered copies may be removed.

        Args:
            storage (SnapshotStorage): Snapshot and its validated storage paths.

        Returns:
            None: The remover retains the storage context.
        """
        self.storage = storage

    @coordinated("storage.path_catalogue")
    def get_removable_paths(self) -> list[Path] | None:
        """Return registered, present real directories; None means legacy state is unknown.

        Returns:
            list[Path] | None: Present registered directories, an empty list when none are present,
            or None when
                installation history is unknown.

        Raises:
            RuntimeError: A previous removal is pending review.
            ValueError: A registered target is unsafe for removal.
        """
        logger.debug("Planning installed-copy removal snapshot=%s", self.storage.snapshot.id)
        recover_storage_transactions(self.storage)
        registry = InstalledCopyRegistry.for_catalogue(
            self.storage.path_catalogue, self.storage.settings
        )
        targets = self._registered_targets(registry)
        if targets is None:
            logger.warning(
                "Installed-copy history is unknown snapshot=%s", self.storage.snapshot.id
            )
            return None
        if targets:
            self._validate_targets(targets)
        paths = RemovalPaths((record.path, record.installation_id) for record in targets)
        logger.debug(
            "Planned installed-copy removal snapshot=%s paths=%s",
            self.storage.snapshot.id,
            len(paths),
        )
        return paths

    @coordinated("storage.path_catalogue")
    def remove_installed_copies(
        self,
        message_callback=None,
        *,
        expected_paths: Collection[Path] | None = None,
        verify_backup: bool = False,
    ) -> Path | None:
        """Back up and remove only destinations recorded by a completed installation.

        Args:
            message_callback (MessageCallback | None): Optional status observer receiving one
                message string; its
                exceptions propagate according to the calling operation.
            expected_paths (Collection[Path] | None): Exact confirmed destinations to check under
                the removal lock.
            verify_backup (bool): Legacy option. All removals verify the backup.

        Returns:
            Path | None: Published backup path, or None when there are no registered local copies to
            remove.

        Raises:
            RuntimeError: Legacy installation history is unknown or a previous removal needs review.
            ExceptionGroup: One or more directories or registration updates failed; successful
            removals remain
                unregistered while failed targets remain recorded.
            NotADirectoryError: A registered destination is no longer a real directory.
            SnapshotIncompleteError: A selected directory cannot be completely backed up; nothing is
            removed.
            ValueError: Backup storage is not configured, a target is unsafe, or the confirmed path
            set differs.
            SourceChangedError: A live directory differs from its published backup; no directory is
            removed.
        """
        logger.info("Removing registered installed copies snapshot=%s", self.storage.snapshot.id)
        recover_storage_transactions(self.storage)
        registry = InstalledCopyRegistry.for_catalogue(
            self.storage.path_catalogue, self.storage.settings
        )
        targets = self._registered_targets(registry)
        if targets is None:
            logger.error(
                "Cannot remove installed copies: installation history is unknown snapshot=%s",
                self.storage.snapshot.id,
            )
            raise RuntimeError(
                "Installed destinations are unknown for this legacy snapshot. "
                "Install it once with this version before automatic removal."
            )
        if expected_paths is not None and {record.path for record in targets} != set(
            expected_paths
        ):
            logger.warning(
                "Confirmed installed-copy paths changed snapshot=%s confirmed=%s current=%s",
                self.storage.snapshot.id,
                len(expected_paths),
                len(targets),
            )
            raise ValueError("The installed folders changed. Review the list and try again.")
        if isinstance(expected_paths, RemovalPaths):
            expected_paths.verify(RemovalPaths((r.path, r.installation_id) for r in targets))
        if not targets:
            registry.set(self.storage.snapshot.id, [])
            logger.info(
                "No registered installed copies to remove snapshot=%s", self.storage.snapshot.id
            )
            return None

        self._validate_targets(targets)
        from snappy.core.snap.operations.removal.service import SnapshotRemovalService

        associations = self._backup_associations(targets)
        return SnapshotRemovalService(self.storage).archive_and_displace(
            list(zip(associations, (record.path for record in targets), strict=True)),
            message_callback=message_callback,
            registered=True,
            confirmed=expected_paths,
        )

    def _registered_targets(self, registry: InstalledCopyRegistry) -> list[InstalledCopy] | None:
        """Read uniquely owned, present directories from the installation registry.

        Args:
            registry (InstalledCopyRegistry): Local registry for the selected catalogue.

        Returns:
            list[InstalledCopy] | None: Present directories in registry order, or None for an
            untracked snapshot.

        Raises:
            RuntimeError: A recorded destination is still pending removal.
            NotADirectoryError: A present registered destination is not a real directory.
        """
        records = registry.get(self.storage.snapshot.id, require_unique=True)
        if records is None:
            return None
        if any(record.state == "removing" for record in records):
            logger.error(
                "A previous installed-copy removal is still pending snapshot=%s",
                self.storage.snapshot.id,
            )
            raise RuntimeError(
                "A previous removal was interrupted; review the local backup before retrying."
            )

        if records and all(record.root_identity is None for record in records):
            return None

        targets = []
        for record in records:
            if record.state != "installed":
                continue
            path = record.path
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                continue
            if is_link_or_junction(path) or not stat.S_ISDIR(mode):
                raise NotADirectoryError(
                    f"Registered install destination '{path}' is not a real directory."
                )
            if not record.matches_root():
                continue
            targets.append(record)
        return targets

    def _validate_targets(self, targets: list[InstalledCopy]) -> None:
        """Check that the registered directories can be selected for removal.

        Args:
            targets (list[InstalledCopy]): Present registered directories.

        Returns:
            None: Every target passes the removal path checks.
        """
        validate_backup_separation(
            (record.path for record in targets),
            client_state_root(self.storage.path_catalogue, self.storage.settings),
        )
        validate_destructive_destinations(
            [(record.folder_id, record.path) for record in targets],
            catalogue_path=self.storage.path_catalogue,
            origin_os=self.storage.snapshot.os_created
            if self.storage.settings.client_state_directory is None
            else None,
            operation="remove installed copies",
            backup_path=self.storage.settings.backup_path,
        )

    @staticmethod
    def _backup_associations(targets: list[InstalledCopy]) -> list[SnapDirAssociation]:
        """Build an archive-only association list for the recorded local destinations.

        Args:
            targets (list[InstalledCopy]): Registered destinations selected for backup.

        Returns:
            list[SnapDirAssociation]: Archive associations using unique IDs and the selected
            absolute paths.
        """
        associations = []
        used_ids = set()
        for index, record in enumerate(targets):
            path = record.path
            folder_id = record.folder_id
            if folder_id in used_ids:
                digest = hashlib.sha256(path.as_posix().encode("utf-8")).hexdigest()
                folder_id = f"{folder_id}_{digest[:12]}"
            while folder_id in used_ids:
                folder_id += "_copy"
            used_ids.add(folder_id)
            associations.append(
                SnapDirAssociation(index=index, original_path=path.as_posix(), folder_id=folder_id)
            )
        return associations

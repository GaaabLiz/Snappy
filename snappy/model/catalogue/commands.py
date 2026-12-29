"""Bind catalogue services to the current application profile."""

from pathlib import Path

from pylizlib.core.os.system import get_system_username

from snappy.application.i18n import tr
from snappy.core.catalogue.commands import CatalogueCommands
from snappy.core.scripts.recovery.sources import exclude_script_recovery
from snappy.core.scripts.recovery.tree_versions import (
    retained_tree_exclusion_entries,
)
from snappy.core.snap import Snapshot, SnapshotCatalogue
from snappy.model.catalogue.associations import (
    delete_associated_folders,
    install_confirmed_snapshot,
)
from snappy.model.catalogue.forms import SnapshotFormData, duplicate_form, snapshot_input
from snappy.model.history import log_action

_service = CatalogueCommands(
    tr=lambda *args, **kwargs: tr(*args, **kwargs),
    log_action=lambda category, action, details: log_action(category, action, details),
    get_system_username=lambda: get_system_username(),
    exclude_script_recovery=exclude_script_recovery,
    retained_tree_exclusion_entries=lambda locks: retained_tree_exclusion_entries(locks),
    install_confirmed_snapshot=install_confirmed_snapshot,
    delete_associated_folders=lambda *args, **kwargs: delete_associated_folders(*args, **kwargs),
)
delete_snapshot = _service.delete_snapshot
create_manual_backup = _service.create_manual_backup
install_snapshot = _service.install_snapshot
remove_installed_folders = _service.remove_installed_folders
sync_snapshot = _service.sync_snapshot


def create_snapshot(
    catalogue: SnapshotCatalogue, form: SnapshotFormData, *, retained_tree_locks: Path | None = None
) -> Snapshot:
    return _service.create_snapshot(
        catalogue, snapshot_input(form), retained_tree_locks=retained_tree_locks
    )


def edit_snapshot(
    catalogue: SnapshotCatalogue,
    original: Snapshot,
    form: SnapshotFormData,
    *,
    retained_tree_locks: Path | None = None,
) -> None:
    _service.edit_snapshot(
        catalogue,
        original,
        snapshot_input(form, original_id=original.id),
        retained_tree_locks=retained_tree_locks,
    )


def local_duplicate_form(
    catalogue: SnapshotCatalogue, snap: Snapshot, *, local_paths: dict[str, Path] | None = None
) -> SnapshotFormData:
    return duplicate_form(_service.local_duplicate_input(catalogue, snap, local_paths=local_paths))


def duplicate_snapshot(
    catalogue: SnapshotCatalogue,
    snap: Snapshot,
    *,
    local_form: SnapshotFormData | None = None,
    retained_tree_locks: Path | None = None,
) -> Snapshot | None:
    return _service.duplicate_snapshot(
        catalogue,
        snap,
        local_form=snapshot_input(local_form) if local_form is not None else None,
        retained_tree_locks=retained_tree_locks,
    )

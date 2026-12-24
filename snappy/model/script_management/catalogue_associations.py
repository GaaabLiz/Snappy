"""Resolve client-local snapshot associations under catalogue coordination."""

import platform
from pathlib import Path

from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain import script_definitions as d
from snappy.model.script_management.catalogue_access import run_catalogue_action


def run_associated_action(
    target: d.FileTarget,
    context: d.EventContext | None,
    resolve_catalogue,
    action,
    *,
    is_cancelled,
    verify_event_snapshot=None,
    on_update=None,
):
    """Resolve a folder and invoke ``action`` before releasing catalogue access.

    Configured and event snapshots use this client's mappings. Installation
    events use the paths captured from that specific installation. Event-based
    access requires positive verification of the captured snapshot identity;
    it fails closed until an identity verifier is available. The callback runs
    on the acquiring worker and must not wait for another worker or write script
    history while the catalogue lock is held.
    """
    event_context = context
    event_verifier = verify_event_snapshot
    if target.location is not d.FileLocation.SNAPSHOT_FOLDER or not target.folder_id:
        raise ValueError("A snapshot association is required")
    if target.association_source is d.AssociationSource.CONFIGURED_SNAPSHOT:
        catalogue_id, snapshot_id = target.catalogue_id, target.snapshot_id
    elif target.association_source in (
        d.AssociationSource.EVENT_SNAPSHOT,
        d.AssociationSource.INSTALLATION,
    ):
        if event_context is None or event_context.snapshot is None:
            raise ValueError("The event has no snapshot")
        if event_verifier is None:
            raise ValueError("Event snapshot identity cannot be verified")
        if (
            target.association_source is d.AssociationSource.INSTALLATION
            and event_context.event is not d.EventType.SNAPSHOT_INSTALLED
        ):
            raise ValueError("Installation associations require an installation event")
        catalogue_id, snapshot_id = event_context.catalogue_id, event_context.snapshot.id
    else:
        raise ValueError("Invalid association source")
    if not catalogue_id or not snapshot_id:
        raise ValueError("A catalogue and snapshot are required")
    catalogue = resolve_catalogue(catalogue_id)
    if catalogue is None:
        raise ValueError("The selected catalogue is unavailable")

    def resolve_and_run():
        if resolve_catalogue(catalogue_id) is not catalogue:
            raise ValueError("The selected catalogue changed while waiting")
        snapshot = catalogue.get_by_id(snapshot_id)
        if snapshot is None:
            raise ValueError("The snapshot is no longer available")
        if target.association_source is not d.AssociationSource.CONFIGURED_SNAPSHOT:
            if event_context is None or event_verifier is None:
                raise ValueError("Event snapshot identity cannot be verified")
            if event_verifier(catalogue, snapshot, event_context) is not True:
                raise ValueError("Event snapshot identity changed or is unavailable")
        folders = {folder.folder_id: folder for folder in snapshot.directories}
        if target.folder_id not in folders:
            raise ValueError("The selected snapshot association is unavailable")
        if target.association_source is d.AssociationSource.INSTALLATION:
            if event_context is None:
                raise ValueError("The installation event is unavailable")
            association = next(
                (item for item in event_context.associations if item.folder_id == target.folder_id),
                None,
            )
            if (
                association is None
                or not association.installation_id
                or catalogue.installation_identity(
                    snapshot_id, association.folder_id, Path(association.path)
                )
                != association.installation_id
            ):
                raise ValueError("The installation has changed or is no longer available")
            mapping = {association.folder_id: Path(association.path)}
        elif catalogue.settings.client_state_directory is not None:
            mapping = catalogue.get_client_paths(snapshot.id)
        elif catalogue.remote_identity is None and snapshot.os_created == platform.system():
            mapping = {key: Path(folder.original_path) for key, folder in folders.items()}
        else:
            raise ValueError("Local folder mappings are unavailable for this client")
        if target.folder_id not in mapping:
            raise ValueError("The selected local folder mapping is unavailable")
        root = Path(mapping[target.folder_id])
        if not root.is_absolute():
            raise ValueError("The associated folder must be an absolute path")
        assert_no_link_components(root)
        if not root.is_dir():
            raise ValueError("The associated folder is unavailable")
        return action(root)

    return run_catalogue_action(
        catalogue, resolve_and_run, is_cancelled=is_cancelled, on_update=on_update
    )

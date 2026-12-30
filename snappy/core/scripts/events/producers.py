"""Capture the eight supported events from completed catalogue operations."""

from contextlib import nullcontext
from pathlib import Path

from snappy.core.scripts import domain as d
from snappy.core.scripts.catalogue.events import execute_catalogue_event
from snappy.core.scripts.events.capture import build_event, capture_catalogue_snapshot


def produce_catalogue_event(
    catalogue,
    catalogue_id: str,
    event: d.EventType,
    snapshot_id: str,
    operation,
    publish,
    *,
    is_cancelled,
    backup_id: str = "",
    associations_from_result=None,
    on_update=None,
    script_chain: tuple[str, ...] = (),
    on_delivery_error=None,
    defer_action_history=nullcontext,
):
    """Capture a successful source event and deliver it after the catalogue lock.

    Deletion and duplication capture their source metadata before the operation.
    Duplication identifies the result under the same lock, even when the library
    returns no snapshot. Installation producers supply their actual association
    paths through ``associations_from_result``. Script-created backups must not
    call this producer, which is reserved for manual backup events.
    """
    if not isinstance(event, d.EventType):
        raise ValueError("Invalid catalogue event")
    if event is d.EventType.BACKUP_DELETED and not backup_id:
        raise ValueError("Backup ID is required")

    def before():
        if event not in (
            d.EventType.SNAPSHOT_DELETED,
            d.EventType.SNAPSHOT_DUPLICATED,
            d.EventType.BACKUP_DELETED,
        ):
            return None, None
        snapshot = catalogue.get_by_id(snapshot_id)
        captured = capture_catalogue_snapshot(catalogue, snapshot) if snapshot else None
        if event is not d.EventType.BACKUP_DELETED and captured is None:
            raise ValueError("The source snapshot is unavailable")
        ids = (
            {item.id for item in catalogue.get_all()}
            if event is d.EventType.SNAPSHOT_DUPLICATED
            else None
        )
        return captured, ids

    def capture(result, previous):
        old, previous_ids = previous
        if event is d.EventType.SNAPSHOT_DELETED:
            return build_event(event, catalogue_id, snapshot=old)
        if event is d.EventType.BACKUP_DELETED:
            return build_event(
                event,
                catalogue_id,
                snapshot=old,
                backup_id=backup_id,
                associated_snapshot_id=snapshot_id,
            )
        source = None
        if event is d.EventType.SNAPSHOT_DUPLICATED:
            source = old
            created = [item for item in catalogue.get_all() if item.id not in previous_ids]
            if len(created) != 1:
                raise ValueError("The duplicated snapshot cannot be identified")
            snapshot = created[0]
        else:
            snapshot = catalogue.get_by_id(snapshot_id)
        if snapshot is None:
            raise ValueError("The event snapshot is unavailable")
        captured = capture_catalogue_snapshot(catalogue, snapshot)
        associations = ()
        if event is d.EventType.SNAPSHOT_INSTALLED:
            if associations_from_result is None:
                raise ValueError("Installation associations are unavailable")
            confirmed = associations_from_result(result)
            associations = tuple(
                d.Association(
                    folder_id,
                    str(path),
                    catalogue.installation_identity(snapshot.id, folder_id, Path(path)) or "",
                )
                for folder_id, path in confirmed
            )
        archive = (
            Path(result)
            if event is d.EventType.BACKUP_CREATED and isinstance(result, Path)
            else None
        )
        return build_event(
            event,
            catalogue_id,
            snapshot=captured,
            source=source,
            associations=associations,
            archive_path=archive,
            script_chain=script_chain,
        )

    return execute_catalogue_event(
        catalogue,
        operation,
        capture,
        publish,
        is_cancelled=is_cancelled,
        before=before,
        defer_action_history=defer_action_history,
        on_update=on_update,
        on_delivery_error=on_delivery_error,
    )

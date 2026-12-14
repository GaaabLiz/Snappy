"""Capture immutable script event data while a catalogue operation owns access."""

from pathlib import Path

from snappy.domain import script_definitions as d
from snappy.model.script_management.validation import validate_event_context


def capture_snapshot(snapshot) -> d.SnapshotContext:
    """Copy the ID, name and current tags before a snapshot can change or disappear."""
    return d.SnapshotContext(snapshot.id, snapshot.name, tuple(snapshot.tags))


def build_event(
    event: d.EventType,
    catalogue_id: str,
    *,
    snapshot: d.SnapshotContext | None = None,
    source: d.SnapshotContext | None = None,
    associations=(),
    backup_id: str = "",
    associated_snapshot_id: str = "",
    archive_path: Path | None = None,
) -> d.EventContext:
    """Build and validate the event data supplied by a successful producer.

    Pass pre-captured metadata for a deleted snapshot or the source and result
    of a duplication. Installation associations are the local paths actually
    selected for that installation. Backup deletion can omit the snapshot when
    its metadata is gone, retaining the backup and associated snapshot IDs.
    """
    context = d.EventContext(
        event,
        catalogue_id,
        snapshot,
        source,
        tuple(d.Association(folder_id, str(path)) for folder_id, path in associations),
        backup_id,
        associated_snapshot_id,
        str(archive_path) if archive_path is not None else "",
    )
    validate_event_context(context)
    return context

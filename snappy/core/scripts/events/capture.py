"""Capture immutable script event data while a catalogue operation owns access."""

from pathlib import Path

from snappy.core.scripts import domain as d
from snappy.core.scripts.validation import validate_event_context


def capture_snapshot(snapshot, *, incarnation_id: str = "") -> d.SnapshotContext:
    """Copy snapshot display data and an optional catalogue-local identity."""
    return d.SnapshotContext(snapshot.id, snapshot.name, tuple(snapshot.tags), incarnation_id)


def capture_catalogue_snapshot(catalogue, snapshot) -> d.SnapshotContext:
    """Capture an identity under the producer's existing catalogue access.

    Legacy snapshots receive an identity once; a later verification never
    provisions one, so a missing token cannot validate a recreated snapshot.
    """
    incarnation = catalogue.snapshot_identity(snapshot.id, provision=True)
    if not incarnation:
        raise ValueError("The snapshot identity is unavailable")
    return capture_snapshot(snapshot, incarnation_id=incarnation)


def verify_event_snapshot(catalogue, snapshot, context: d.EventContext) -> bool:
    """Verify a captured snapshot without creating or replacing its identity."""
    if context.snapshot is None or not context.snapshot.incarnation_id:
        return False
    return (
        snapshot.id == context.snapshot.id
        and catalogue.snapshot_identity(snapshot.id) == context.snapshot.incarnation_id
    )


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
    script_chain: tuple[str, ...] = (),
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
        tuple(
            item if isinstance(item, d.Association) else d.Association(item[0], str(item[1]))
            for item in associations
        ),
        backup_id,
        associated_snapshot_id,
        str(archive_path) if archive_path is not None else "",
        script_chain,
    )
    validate_event_context(context)
    return context

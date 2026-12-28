"""Resolve a snapshot input under the selected catalogue lock."""

from snappy.core.scripts import domain as d
from snappy.core.scripts.catalogue.access import run_catalogue_action
from snappy.core.scripts.events.capture import capture_catalogue_snapshot


def capture_snapshot_input(catalogue_id, snapshot_id, resolve_catalogue, is_cancelled):
    catalogue = resolve_catalogue(catalogue_id) if resolve_catalogue else None
    if catalogue is None:
        raise ValueError("The selected catalogue is unavailable")

    def read():
        snapshot = catalogue.get_by_id(snapshot_id)
        if (
            snapshot is None
            or resolve_catalogue is None
            or resolve_catalogue(catalogue_id) is not catalogue
        ):
            raise ValueError("The selected snapshot is unavailable")
        return d.SnapshotValue(catalogue_id, capture_catalogue_snapshot(catalogue, snapshot))

    return run_catalogue_action(catalogue, read, is_cancelled=is_cancelled)

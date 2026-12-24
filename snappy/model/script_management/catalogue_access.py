"""Run script catalogue work under the same gate as manual operations."""

import os
from collections.abc import Callable
from pathlib import Path

from pylizlib.core.os.paths.safety import assert_no_link_components
from pylizlib.core.os.snap import SnapshotOperationCancelled, run_snapshot_operation
from pylizlib.core.os.snap.storage.coordination import catalogue_access


class CatalogueActionCancelled(Exception):
    """Stop interrupted a script while it was waiting for catalogue access."""


def run_catalogue_action(
    catalogue, action: Callable, *, is_cancelled, on_update=None, translate_cancellation=True
):
    """Execute on the current worker, holding the catalogue gate throughout.

    Capture the selected root before waiting and reject a changed selection or
    filesystem identity after acquisition. Remote identity verification uses
    the library's existing verifier on both sides of lock acquisition. The
    action must not dispatch work to a second worker or publish script history
    while the lock is held. Catalogue event producers preserve the library's
    cancellation signal for the surrounding dashboard operation.
    """
    selected = Path(catalogue.path_catalogue).absolute()
    assert_no_link_components(selected)
    if not selected.is_dir():
        raise ValueError("The selected catalogue is unavailable")
    initial = selected.stat()
    remote = catalogue.remote_identity

    def guarded():
        with catalogue_access(selected, verify_root=remote.verify if remote else None):
            if (
                Path(catalogue.path_catalogue).absolute() != selected
                or catalogue.remote_identity != remote
            ):
                raise ValueError("The selected catalogue changed while waiting")
            assert_no_link_components(selected)
            if not os.path.samestat(initial, selected.stat()):
                raise ValueError("The catalogue directory changed while waiting")
            return action()

    try:
        return run_snapshot_operation(guarded, is_cancelled=is_cancelled, on_update=on_update)
    except SnapshotOperationCancelled as error:
        if not translate_cancellation:
            raise
        raise CatalogueActionCancelled("Catalogue wait cancelled") from error

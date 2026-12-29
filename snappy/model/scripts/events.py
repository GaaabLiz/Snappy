"""Connect catalogue operation producers to one local script event dispatcher."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from snappy.core.scripts import domain as d
from snappy.core.scripts.events.producers import produce_catalogue_event
from snappy.model.history import defer_action_history


@dataclass(frozen=True)
class CatalogueEventRequest:
    """The information known before a catalogue operation starts.

    Snapshot metadata is captured by the producer under the catalogue lock;
    installation associations are the confirmed local destinations. For a
    duplication, ``source_snapshot_id`` identifies the original snapshot.
    """

    trigger: d.EventType
    catalogue_path: Path
    snapshot_id: str | None = None
    snapshot_name: str | None = None
    associations: tuple[tuple[str, Path], ...] = ()
    archive: Path | None = None
    successful: bool = True
    tags: tuple[str, ...] = ()
    source_snapshot_id: str | None = None


def catalogue_identity(catalogue) -> str:
    """Identify a remote catalogue by UUID and a local catalogue by its path."""
    remote = catalogue.remote_identity
    return (
        remote.catalogue_id.hex if remote is not None else str(catalogue.path_catalogue.resolve())
    )


class CatalogueEventBridge(QObject):
    """Deliver events only in the process completing the source operation.

    This is the single bridge for the new script workspace. It does not invoke
    or subscribe the previous script service, preventing duplicate dispatch.
    """

    warning = Signal(str)

    def __init__(self, delivery, *, parent=None):
        super().__init__(parent)
        self.delivery = delivery

    def perform(self, catalogue, request: CatalogueEventRequest, operation):
        """Run and capture one source operation; report delivery errors separately."""
        if not request.successful:
            return operation()
        if Path(catalogue.path_catalogue).absolute() != Path(request.catalogue_path).absolute():
            raise ValueError("The selected catalogue changed before the operation")
        snapshot_id = (
            request.source_snapshot_id
            if request.trigger is d.EventType.SNAPSHOT_DUPLICATED
            else request.snapshot_id
        ) or ""
        return produce_catalogue_event(
            catalogue,
            catalogue_identity(catalogue),
            request.trigger,
            snapshot_id,
            operation,
            self.delivery.publish,
            is_cancelled=lambda: False,
            defer_action_history=defer_action_history,
            backup_id=request.archive.name if request.archive else "",
            associations_from_result=lambda _: request.associations,
            on_delivery_error=lambda error: self.warning.emit(str(error)),
        )


def with_catalogue_event(bridge, catalogue, request, operation):
    """Wrap an operation when the script workspace is available."""
    if bridge is None:
        return operation
    return lambda: bridge.perform(catalogue, request, operation)

"""Immutable inputs to catalogue event capture."""

from dataclasses import dataclass
from pathlib import Path

from snappy.core.scripts import domain as d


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
    script_chain: tuple[str, ...] = ()


def catalogue_identity(catalogue) -> str:
    """Identify a remote catalogue by UUID and a local catalogue by its path."""
    remote = catalogue.remote_identity
    return (
        remote.catalogue_id.hex if remote is not None else str(catalogue.path_catalogue.resolve())
    )

"""Build the current environment for script definition validation."""

from snappy.core.scripts.definitions.store import (
    ActionCatalogueOption,
    ActionSnapshotOption,
    LocalEnvironment,
)
from snappy.core.scripts.events.request import catalogue_identity


def definition_environment(catalogue, shells, snapshots) -> LocalEnvironment:
    profiles = frozenset((item.family.value, item.executable) for item in shells)
    snapshots = tuple(snapshots)
    identity = catalogue_identity(catalogue)
    identifiers = frozenset(snapshot.id for snapshot in snapshots)
    options = tuple(
        ActionSnapshotOption(
            snapshot.id,
            snapshot.name,
            tuple(
                (association.folder_id, str(association.original_path))
                for association in snapshot.directories
            ),
        )
        for snapshot in snapshots
    )
    return LocalEnvironment(
        profiles,
        {identity: identifiers},
        (ActionCatalogueOption(identity, str(catalogue.path_catalogue), options),),
    )

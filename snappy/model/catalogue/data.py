from dataclasses import dataclass, field
from pathlib import Path

from snappy.core.snap import Snapshot, SnapshotBackupInfo, SnapshotCatalogueStatistics


@dataclass
class SnappySnapshotData:
    """Snapshot list and catalogue statistics from one dashboard refresh."""

    snapshot_list: list[Snapshot]
    home_statistics: SnapshotCatalogueStatistics | None = None
    backup_count: int | None = None
    backups: list[SnapshotBackupInfo] | None = None
    unreadable_snapshots: tuple[tuple[Path, str], ...] = ()
    associated_folder_availability: dict[str, tuple[int, int]] = field(default_factory=dict)
    installed_copy_paths: dict[str, list[Path] | None] = field(default_factory=dict)

from dataclasses import dataclass, field
from pathlib import Path

from pylizlib.qtfw.domain.sw import SoftwareData

from snappy.core.catalogue.domain import DuplicateMode as DuplicateMode
from snappy.core.catalogue.domain import SnappySnapshotData as SnappySnapshotData
from snappy.core.catalogue.domain import SnapshotFormData as SnapshotFormData
from snappy.core.snap import Snapshot, SnapshotBackupInfo, SnapshotCatalogueStatistics


@dataclass
class SnappyData:
    """
    Data class representing the overall application data model.

    This class holds the state for monitored software, monitored services,
    and all tracked snapshot data.
    """

    monitored_software: list[SoftwareData] | None = None
    monitored_services: list[SoftwareData] | None = None
    snapshots: list[Snapshot] = field(default_factory=list)
    home_statistics: SnapshotCatalogueStatistics | None = None
    backup_count: int | None = None
    backups: list[SnapshotBackupInfo] | None = None
    unreadable_snapshots: tuple[tuple[Path, str], ...] = ()
    associated_folder_availability: dict[str, tuple[int, int]] = field(default_factory=dict)
    installed_copy_paths: dict[str, list[Path] | None] = field(default_factory=dict)

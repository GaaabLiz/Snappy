from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import NotRequired, TypedDict

from pylizlib.core.os.snap import Snapshot, SnapshotBackupInfo, SnapshotCatalogueStatistics
from pylizlib.qtfw.domain.sw import SoftwareData


class DuplicateMode(Enum):
    CAPTURED = auto()
    LOCAL = auto()
    LOCAL_MANUAL = auto()


class SnapshotFormData(TypedDict):
    """Values collected by the snapshot form for creation or editing."""

    id: str
    name: str
    desc: str
    tags: list[str]
    custom_data: dict[str, str]
    custom_data_remove: NotRequired[tuple[str, ...]]
    directories: list[str]
    directories_changed: bool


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


# @dataclass
# class SnappySettingsData:
#     starred_dirs: list[Path] = None
#     starred_files: list[Path] = None
#     starred_exes: list[Path] = None
#     tags: list[str] = None
#     custom_snap_data: list[str] = None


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

from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import NotRequired, TypedDict

from snappy.core.snap import Snapshot, SnapshotBackupInfo, SnapshotCatalogueStatistics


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

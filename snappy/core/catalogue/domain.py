from dataclasses import dataclass
from enum import Enum, auto


class DuplicateMode(Enum):
    CAPTURED = auto()
    LOCAL = auto()
    LOCAL_MANUAL = auto()


@dataclass(frozen=True)
class SnapshotInput:
    """Snapshot metadata and source selections for a catalogue command."""

    id: str
    name: str
    desc: str
    tags: list[str]
    custom_data: dict[str, str]
    directories: list[str]
    directories_changed: bool
    custom_data_remove: tuple[str, ...] = ()
    folder_ids: tuple[str | None, ...] | None = None

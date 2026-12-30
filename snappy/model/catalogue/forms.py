"""Map mutable dialog values to catalogue command inputs."""

from pathlib import Path
from typing import NotRequired, TypedDict

from snappy.core.catalogue.domain import SnapshotInput
from snappy.core.snap.operations.destinations import validate_destructive_destinations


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
    folder_ids: NotRequired[tuple[str | None, ...]]


def snapshot_input(form: SnapshotFormData, *, original_id: str | None = None) -> SnapshotInput:
    return SnapshotInput(
        id=original_id if original_id is not None else form["id"],
        name=form["name"],
        desc=form["desc"],
        tags=list(form["tags"]),
        custom_data=dict(form["custom_data"]),
        custom_data_remove=form.get("custom_data_remove", ()),
        directories=list(form["directories"]),
        directories_changed=form["directories_changed"],
        folder_ids=form.get("folder_ids"),
    )


def duplicate_form(draft: SnapshotInput) -> SnapshotFormData:
    return SnapshotFormData(
        id=draft.id,
        name=draft.name,
        desc=draft.desc,
        tags=draft.tags,
        custom_data=draft.custom_data,
        directories=draft.directories,
        directories_changed=draft.directories_changed,
    )


def validate_installation_folders(
    data: SnapshotFormData, catalogue_path: Path, origin_os: str | None
) -> None:
    """Check all submitted paths as one installation plan before accepting the form."""
    validate_destructive_destinations(
        ((str(number), path) for number, path in enumerate(data["directories"], 1)),
        catalogue_path=catalogue_path,
        origin_os=origin_os,
        operation="install snapshot",
    )

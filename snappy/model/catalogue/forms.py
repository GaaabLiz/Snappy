"""Map mutable dialog values to catalogue command inputs."""

from typing import NotRequired, TypedDict

from snappy.core.catalogue.domain import SnapshotInput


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

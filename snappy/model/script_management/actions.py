"""Resolve Snappy action targets and delegate file operations to pylizlib."""

import platform
from functools import partial
from pathlib import Path

from loguru import logger
from pylizlib.core.data.structured_text import StructuredTextError
from pylizlib.core.data.text.replacement import TextReplacementLimitError
from pylizlib.core.os.filesystem import text_replacement
from pylizlib.core.os.filesystem.text_replacement import (
    PartialReplacementError,
    PublicationError,
    ReplacementTarget,
)
from pylizlib.core.os.snap import BackupType, SnapshotCatalogue

from snappy.application.i18n import tr
from snappy.domain.scripts import CreateBackup, ReplaceLocation, ReplaceText, ScriptEvent, Trigger
from snappy.model.catalogue_commands import create_manual_backup
from snappy.model.script_management.replacement_rules import (
    DEFAULT_REGEX_TIMEOUT_SECONDS,
    MAX_REPLACEMENT_SIZE,
    replacement_limit_message,
    updated_text,
)
from snappy.model.script_management.storage import relative_file_path

_RECOVERY_PREFIX = ".snappy-replacement-"
_FILE_ERROR_LABELS = {
    "Choose a file outside the protected paths.": (
        "Choose a file outside Snappy’s managed directories."
    ),
    "The replacement target must be an existing regular file.": (
        "The script target must be an existing regular file."
    ),
    "The target file changed during replacement.": (
        "The target file changed while the script was running."
    ),
    "The replacement requires a text file.": "The script requires a text file.",
}


def plan_replacement(
    action: ReplaceText, catalogue: SnapshotCatalogue
) -> tuple[ReplacementTarget, ...]:
    try:
        return text_replacement.plan_replacement(replacement_paths(action, None, catalogue))
    except StructuredTextError as error:
        raise ValueError(_replacement_message(error)) from error


def replace_text(
    action: ReplaceText,
    event: ScriptEvent | None,
    *,
    catalogue: SnapshotCatalogue | None = None,
    protected: tuple[Path, ...] = (),
    confirmed_paths: tuple[Path, ...] | None = None,
    confirmed_targets: tuple[ReplacementTarget, ...] | None = None,
    recovery_paths: list[Path] | None = None,
    max_size: int | None = None,
    regex_timeout_seconds: float | None = None,
) -> tuple[Path, ...]:
    max_size = MAX_REPLACEMENT_SIZE if max_size is None else max_size
    regex_timeout_seconds = (
        DEFAULT_REGEX_TIMEOUT_SECONDS
        if regex_timeout_seconds is None
        else regex_timeout_seconds
    )
    paths = replacement_paths(action, event, catalogue)
    if confirmed_paths is not None and set(paths) != set(confirmed_paths):
        raise ValueError(tr("The target files changed. Review the confirmation and try again."))
    try:
        changes = text_replacement.replace_text_files(
            paths,
            partial(
                _apply_rule,
                action,
                max_size=max_size,
                regex_timeout_seconds=regex_timeout_seconds,
            ),
            max_size=max_size,
            recovery_prefix=_RECOVERY_PREFIX,
            protected=protected,
            confirmed_targets=confirmed_targets,
        )
    except (
        PartialReplacementError,
        PublicationError,
        StructuredTextError,
        TextReplacementLimitError,
    ) as error:
        if recovery_paths is not None:
            recovery_paths.extend(_retained_paths(error))
        raise ValueError(_replacement_message(error, max_size)) from error
    if recovery_paths is not None:
        recovery_paths.extend(change.recovery_path for change in changes)
    logger.info("Script replacement complete changed_files={} targets={}", len(changes), len(paths))
    return paths


def _apply_rule(
    action: ReplaceText,
    text: str,
    *,
    max_size: int | None = None,
    regex_timeout_seconds: float | None = None,
) -> str:
    return updated_text(
        text,
        action,
        max_size=max_size,
        regex_timeout_seconds=regex_timeout_seconds,
    )


def _retained_paths(error: Exception) -> tuple[Path, ...]:
    if isinstance(error, PartialReplacementError):
        return tuple(change.recovery_path for change in error.changes) + _retained_paths(
            error.cause
        )
    if isinstance(error, PublicationError):
        return (error.recovery_path,)
    return ()


def _replacement_message(error: Exception, max_size: int | None = None) -> str:
    max_size = MAX_REPLACEMENT_SIZE if max_size is None else max_size
    if isinstance(error, PartialReplacementError):
        message = f"{error.path}\n{_replacement_message(error.cause, max_size)}"
        if error.changes:
            paths = "; ".join(str(change.path) for change in error.changes)
            message += "\n" + tr("Files already updated: {paths}", paths=paths)
        return message
    if isinstance(error, PublicationError):
        lines = [_replacement_message(error.cause, max_size)]
        if error.published:
            lines.append(tr("The replacement was already published at {path}.", path=error.path))
        lines.append(tr("The previous file was preserved at {path}.", path=error.recovery_path))
        return "\n".join(lines)
    if isinstance(error, StructuredTextError):
        return tr(_FILE_ERROR_LABELS.get(error.template, error.template), **error.values)
    if isinstance(error, TextReplacementLimitError):
        return replacement_limit_message(max_size)
    return str(error)


def replacement_paths(
    action: ReplaceText, event: ScriptEvent | None, catalogue: SnapshotCatalogue | None
) -> tuple[Path, ...]:
    if action.location == ReplaceLocation.LOCAL:
        return (Path(action.path),)
    if action.location == ReplaceLocation.TRIGGER:
        associations = event.associations if event else ()
    elif (
        event
        and event.trigger == Trigger.SNAPSHOT_INSTALLED
        and event.snapshot_id == action.snapshot_id
    ):
        associations = event.associations
    else:
        snapshot = catalogue.get_by_id(action.snapshot_id) if catalogue else None
        if snapshot is None or snapshot.os_created != platform.system():
            raise ValueError(tr("The target snapshot is unavailable on this system."))
        associations = tuple(
            (folder.folder_id, Path(folder.original_path)) for folder in snapshot.directories
        )
    relative = relative_file_path(action.path)
    paths = tuple(
        dict.fromkeys(
            root.joinpath(*relative.parts)
            for key, root in associations
            if not action.folder_id or key == action.folder_id
        )
    )
    if not paths:
        raise ValueError(tr("The selected associated folder is unavailable."))
    if action.folder_id:
        return paths
    existing = tuple(path for path in paths if path.exists() or path.is_symlink())
    if not existing:
        raise ValueError(tr("The relative file was not found in any associated folder."))
    return existing


def create_backup(
    catalogue: SnapshotCatalogue, action: CreateBackup, event: ScriptEvent | None
) -> None:
    snapshot_id = action.snapshot_id or (event.snapshot_id if event else None)
    if not snapshot_id:
        raise ValueError(tr("The event did not provide a snapshot to back up."))
    snapshot = catalogue.get_by_id(snapshot_id)
    if snapshot is None or catalogue.settings.backup_path is None:
        raise ValueError(tr("The snapshot or backup folder is unavailable."))
    backup_type = (
        BackupType.ASSOCIATED_DIRECTORIES if action.local else BackupType.SNAPSHOT_DIRECTORY
    )
    logger.debug("Creating script backup snapshot_id={} backup_type={}", snapshot_id, backup_type)
    create_manual_backup(
        catalogue, snapshot, backup_type, expected_backup_path=catalogue.settings.backup_path
    )

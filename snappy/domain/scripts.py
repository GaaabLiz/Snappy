"""Shared domain types for script configuration, actions, and execution history."""

from dataclasses import dataclass
from enum import StrEnum
from os import stat_result
from pathlib import Path

from pylizlib.core.os.paths.identity import same_filesystem_entry


class Trigger(StrEnum):
    SNAPSHOT_INSTALLED = "snapshot_installed"
    SNAPSHOT_CREATED = "snapshot_created"
    SNAPSHOT_EDITED = "snapshot_edited"
    SNAPSHOT_DELETED = "snapshot_deleted"
    SNAPSHOT_DUPLICATED = "snapshot_duplicated"
    LOCAL_FOLDERS_UPDATED = "local_folders_updated"
    BACKUP_CREATED = "backup_created"
    BACKUP_DELETED = "backup_deleted"


LIVE_SNAPSHOT_TRIGGERS = frozenset(
    {
        Trigger.SNAPSHOT_INSTALLED,
        Trigger.SNAPSHOT_CREATED,
        Trigger.SNAPSHOT_EDITED,
        Trigger.SNAPSHOT_DUPLICATED,
        Trigger.LOCAL_FOLDERS_UPDATED,
        Trigger.BACKUP_CREATED,
    }
)


@dataclass(frozen=True)
class ScriptEvent:
    trigger: Trigger
    catalogue_path: Path
    snapshot_id: str | None = None
    snapshot_name: str | None = None
    associations: tuple[tuple[str, Path], ...] = ()
    archive: Path | None = None
    successful: bool = True
    tags: tuple[str, ...] = ()
    source_snapshot_id: str | None = None


class Shell(StrEnum):
    POSIX = "sh"
    POWERSHELL = "powershell"
    CMD = "cmd"


@dataclass(frozen=True)
class ShellProfile:
    name: str
    executable: str
    family: Shell


@dataclass(frozen=True)
class Variable:
    key: str
    value: str


@dataclass(frozen=True)
class Command:
    id: str
    name: str
    shell: Shell
    executable: str
    text: str
    variables: tuple[str, ...] = ()
    timeout_seconds: int = 60
    output_encoding: str = ""


@dataclass(frozen=True)
class LiteralReplacement:
    find: str
    replacement: str


@dataclass(frozen=True)
class RegexReplacement:
    pattern: str
    replacement: str
    first_only: bool = True


@dataclass(frozen=True)
class IniReplacement:
    section: str
    key: str
    value: str


@dataclass(frozen=True)
class JsonReplacement:
    key: str
    value: str


ReplacementRule = LiteralReplacement | RegexReplacement | IniReplacement | JsonReplacement


class ReplaceLocation(StrEnum):
    LOCAL = "local"
    TRIGGER = "trigger"
    SNAPSHOT = "snapshot"


@dataclass(frozen=True)
class ReplaceText:
    path: str
    rule: ReplacementRule
    folder_id: str = ""
    location: ReplaceLocation = ReplaceLocation.LOCAL
    snapshot_id: str = ""


@dataclass(frozen=True)
class ReplacementTarget:
    path: Path
    original: stat_result
    parent: stat_result


@dataclass(frozen=True)
class CreateBackup:
    snapshot_id: str = ""
    local: bool = False


@dataclass(frozen=True)
class RunCommands:
    command_ids: tuple[str, ...]
    working_directory: str = ""


ScriptAction = ReplaceText | CreateBackup | RunCommands


@dataclass(frozen=True)
class Script:
    id: str
    name: str
    action: ScriptAction
    trigger: Trigger | None = None
    enabled: bool = True
    catalogue_path: str = ""
    snapshot_id: str = ""

    snapshot_ids: tuple[str, ...] = ()
    snapshot_tags: tuple[str, ...] = ()

    def applies_to_catalogue(self, path: Path) -> bool:
        try:
            return not self.catalogue_path or same_filesystem_entry(self.catalogue_path, path)
        except ValueError:
            return False

    def matches(self, event: ScriptEvent) -> bool:
        return self.matches_target(event) and (
            not self.snapshot_tags or not set(self.snapshot_tags).isdisjoint(event.tags)
        )

    def matches_target(self, event: ScriptEvent) -> bool:
        snapshot_id = event.source_snapshot_id or event.snapshot_id
        return (
            self.enabled
            and event.successful
            and self.trigger == event.trigger
            and self.applies_to_catalogue(event.catalogue_path)
            and (not self.snapshot_id or self.snapshot_id == snapshot_id)
            and (not self.snapshot_ids or snapshot_id in self.snapshot_ids)
        )


@dataclass(frozen=True)
class ScriptConfiguration:
    variables: tuple[Variable, ...] = ()
    commands: tuple[Command, ...] = ()
    scripts: tuple[Script, ...] = ()


@dataclass(frozen=True)
class RunRecord:
    date: str
    script_name: str
    trigger: Trigger | None
    duration: float
    success: bool
    code: int | None = None
    reason: str = ""
    output: str = ""
    action: str = ""
    catalogue: str = ""
    snapshot: str = ""
    working_directory: str = ""
    commands: tuple[str, ...] = ()
    target: str = ""
    output_truncated: bool = False
    recovery_paths: tuple[str, ...] = ()
    script_id: str = ""
    log_id: str = ""
    timezone: str = ""
    command_count: int = 0
    shells: tuple[str, ...] = ()
    command_runs: tuple[tuple[str, str, str, str], ...] = ()
    cancelled: bool = False


class ScriptPresentation:
    TRIGGER_NAMES = {
        Trigger.SNAPSHOT_INSTALLED: "Snapshot installed",
        Trigger.SNAPSHOT_CREATED: "Snapshot created",
        Trigger.SNAPSHOT_EDITED: "Snapshot modified",
        Trigger.SNAPSHOT_DELETED: "Snapshot deleted",
        Trigger.SNAPSHOT_DUPLICATED: "Snapshot duplicated",
        Trigger.LOCAL_FOLDERS_UPDATED: "Local folders updated",
        Trigger.BACKUP_CREATED: "Manual backup created",
        Trigger.BACKUP_DELETED: "Manual backup deleted",
    }

    @staticmethod
    def action_name(script: Script) -> str:
        if isinstance(script.action, ReplaceText):
            return "Replace text in a file"
        if isinstance(script.action, CreateBackup):
            return "Create snapshot backup"
        return "Shell commands"

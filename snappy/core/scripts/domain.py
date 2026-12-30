"""Data types describing scripts, resources, events, and executions.

These definitions contain data, not UI, filesystem operations, or execution.
The persistent script definition is separate from each execution of it.
"""

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum


class VariableType(StrEnum):
    """Supported values for a reusable variable: text, number, or path."""

    STRING = "string"
    NUMBER = "number"
    PATH = "path"


@dataclass(frozen=True)
class PreviousValue:
    """A previously used variable value and the UTC time it was recorded.

    History remains available even when the variable type changes.
    """

    value: str | int | float
    changed_at: datetime


@dataclass(frozen=True)
class Variable:
    """A reusable value referenced by commands through its unique key.

    ``value=None`` means the value was omitted from a shared definition; an
    empty string is a supplied value. ``history`` contains previous values.
    Creation and modification timestamps are in UTC.
    """

    key: str
    type: VariableType
    author: str
    created_at: datetime
    modified_at: datetime
    description: str = ""
    # None means omitted for exchange; an empty string is a supplied value.
    value: str | int | float | None = None
    history: tuple[PreviousValue, ...] = ()


def validate_variable(variable: Variable, *, local: bool = False) -> None:
    """Validate the definition; local variables must have a current value."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", variable.key):
        raise ValueError("Invalid variable key")
    if not isinstance(variable.type, VariableType):
        raise ValueError("Invalid variable type")
    if not isinstance(variable.author, str) or not isinstance(variable.description, str):
        raise ValueError("Invalid variable metadata")
    for timestamp in (
        variable.created_at,
        variable.modified_at,
        *(entry.changed_at for entry in variable.history),
    ):
        if not isinstance(timestamp, datetime) or timestamp.utcoffset() != timedelta(0):
            raise ValueError("Timestamp must be UTC")
    if local and variable.value is None:
        raise ValueError("Local variable requires a value")
    # History may contain values of earlier types after a type change.
    values = (variable.value,) if variable.value is not None else ()
    for value in values:
        if variable.type in (VariableType.STRING, VariableType.PATH):
            valid = isinstance(value, str) and "\x00" not in value
        else:
            valid = type(value) is int or (type(value) is float and math.isfinite(value))
        if not valid:
            raise ValueError("Value does not match variable type")
    for entry in variable.history:
        if type(entry.value) not in (str, int, float) or (
            isinstance(entry.value, str) and "\x00" in entry.value
        ):
            raise ValueError("Invalid history value")
        if type(entry.value) is float and not math.isfinite(entry.value):
            raise ValueError("Invalid history value")


class EventType(StrEnum):
    """Application events that may start an automatic trigger."""

    SNAPSHOT_INSTALLED = "snapshot_installed"
    SNAPSHOT_CREATED = "snapshot_created"
    SNAPSHOT_EDITED = "snapshot_edited"
    SNAPSHOT_DELETED = "snapshot_deleted"
    SNAPSHOT_DUPLICATED = "snapshot_duplicated"
    LOCAL_FOLDERS_UPDATED = "local_folders_updated"
    BACKUP_CREATED = "backup_created"
    BACKUP_DELETED = "backup_deleted"


class CatalogueScope(StrEnum):
    """Whether an automatic trigger matches every catalogue or one selected catalogue."""

    ALL = "all"
    SELECTED = "selected"


class TargetSource(StrEnum):
    """Choose a configured snapshot, the event snapshot, or a local folder."""

    CONFIGURED = "configured"
    EVENT = "event"
    LOCAL_FOLDER = "local_folder"


class FileLocation(StrEnum):
    """Resolve a file from an absolute path, the working directory, or a snapshot folder."""

    LOCAL = "local"
    WORKING_DIRECTORY = "working_directory"
    SNAPSHOT_FOLDER = "snapshot_folder"


class AssociationSource(StrEnum):
    """Choose which snapshot or installation supplies a folder association."""

    CONFIGURED_SNAPSHOT = "configured_snapshot"
    EVENT_SNAPSHOT = "event_snapshot"
    INSTALLATION = "installation"


class BackupType(StrEnum):
    """Select the snapshot directory or its associated local folders for a backup."""

    SNAPSHOT = "snapshot"
    LOCAL_FOLDERS = "local_folders"


@dataclass(frozen=True)
class Provenance:
    """Identify the repository, template, and revision from which a script was copied."""

    repository: str
    template_id: str
    revision: str


@dataclass(frozen=True)
class Command:
    """A reusable shell command referenced by ID from one or more actions.

    The shell and executable identify a profile; ``variables`` lists the
    variable keys passed to it. Timeout is in seconds. Text is data here and
    is never executed while definitions are loaded.
    """

    id: str
    name: str
    author: str
    created_at: datetime
    modified_at: datetime
    text: str
    shell: str
    executable: str
    variables: tuple[str, ...] = ()
    description: str = ""
    timeout_seconds: int = 60
    output_encoding: str = ""
    load_profile: bool = False
    interactive: bool = False


@dataclass(frozen=True)
class Node:
    """Common identity and display metadata for a trigger or an action.

    The ID is stable and unique within one script, even when names coincide.
    """

    id: str
    name: str
    description: str = ""


@dataclass(frozen=True)
class Trigger(Node):
    """Base class for a possible way to start a script."""

    pass


@dataclass(frozen=True)
class ManualTrigger(Trigger):
    """Start the script explicitly through Play; it has no extra parameters."""

    pass


@dataclass(frozen=True)
class AutomaticTrigger(Trigger):
    """Start on an application event when catalogue and snapshot filters match.

    Snapshot IDs belong to the selected catalogue. Multiple tags match when
    the event snapshot has at least one of them.
    """

    event: EventType = EventType.SNAPSHOT_INSTALLED
    catalogue_scope: CatalogueScope = CatalogueScope.ALL
    catalogue_id: str = ""
    snapshot_ids: tuple[str, ...] = ()
    snapshot_tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Action(Node):
    """Base class for one ordered step performed by a script execution."""

    pass


@dataclass(frozen=True)
class FileTarget:
    """Describe a file without resolving or opening it.

    ``location`` selects an absolute local path, a path relative to the run
    directory, or a path inside an associated snapshot folder. For the latter,
    ``association_source`` says whether that folder is configured explicitly,
    obtained from the event snapshot, or supplied by the installation.
    """

    location: FileLocation
    path: str
    association_source: AssociationSource = AssociationSource.CONFIGURED_SNAPSHOT
    catalogue_id: str = ""
    snapshot_id: str = ""
    folder_id: str = ""


@dataclass(frozen=True)
class ReplaceText(Action):
    """Replace exactly one literal match in the target file."""

    target: FileTarget | None = None
    find: str = ""
    replacement: str = ""


@dataclass(frozen=True)
class ReplaceRegex(Action):
    """Replace the first or all matches of a regular expression in the target file."""

    target: FileTarget | None = None
    pattern: str = ""
    replacement: str = ""
    first_only: bool = True


@dataclass(frozen=True)
class SetIni(Action):
    """Set an existing INI key in a named section of the target file."""

    target: FileTarget | None = None
    section: str = ""
    key: str = ""
    value: str = ""


@dataclass(frozen=True)
class SetJson(Action):
    """Set an existing root JSON property while preserving the supplied JSON value type."""

    target: FileTarget | None = None
    key: str = ""
    # JSON values retain their native types.
    value: object = None


@dataclass(frozen=True)
class CreateBackup(Action):
    """Back up a snapshot or archive a standalone local folder."""

    source: TargetSource = TargetSource.CONFIGURED
    backup_type: BackupType = BackupType.SNAPSHOT
    catalogue_id: str = ""
    snapshot_id: str = ""
    local_folder: str = ""
    backup_directory: str = ""
    include_previous_versions: bool = False


@dataclass(frozen=True)
class ReplaceLocalEntry(Action):
    """Copy one source entry to a full destination path, replacing it as a whole."""

    source_directory: str = ""
    relative_path: str = ""
    destination: str = ""


class ZipDestination(StrEnum):
    WORKING_DIRECTORY = "working_directory"
    CUSTOM = "custom"


@dataclass(frozen=True)
class ExtractZip(Action):
    """Extract a ZIP to the run directory or a configured local folder."""

    archive: str = ""
    destination: ZipDestination = ZipDestination.WORKING_DIRECTORY
    custom_directory: str = ""
    replace_contents: bool = False


@dataclass(frozen=True)
class InstallSnapshot(Action):
    """Install a snapshot selected from the current catalogue."""

    catalogue_id: str = ""
    snapshot_id: str = ""


@dataclass(frozen=True)
class RunCommand(Action):
    """Execute one reusable command identified by ``command_id``."""

    command_id: str = ""


class NodeValueType(StrEnum):
    STRING = "string"
    NUMBER = "number"
    PATH = "path"
    SNAPSHOT = "snapshot"
    BOOLEAN = "boolean"


@dataclass(frozen=True)
class InputNode(Node):
    value_type: NodeValueType = NodeValueType.STRING
    prompt: str = ""


@dataclass(frozen=True)
class ShowAlert(Action):
    message: str = ""


@dataclass(frozen=True)
class DataLink:
    source_id: str
    target_id: str


@dataclass(frozen=True)
class OutputReference:
    node_id: str
    output: str


@dataclass(frozen=True)
class FieldBinding:
    node_id: str
    field: str
    parts: tuple[str | OutputReference, ...]


@dataclass(frozen=True)
class SnapshotValue:
    catalogue_id: str
    snapshot: "SnapshotContext"


class ScriptIcon(StrEnum):
    AUTOMATIC = "automatic"
    SCRIPT = "script"
    PLAY = "play"
    BACKUP = "backup"
    TERMINAL = "terminal"
    FILE = "file"
    FOLDER = "folder"
    SETTINGS = "settings"
    CLOCK = "clock"


class ScriptColor(StrEnum):
    AUTOMATIC = "automatic"
    TEAL = "teal"
    BLUE = "blue"
    PURPLE = "purple"
    AMBER = "amber"
    GREEN = "green"
    ROSE = "rose"
    RED = "red"
    INDIGO = "indigo"
    CYAN = "cyan"
    SLATE = "slate"
    ORANGE = "orange"
    LIME = "lime"
    PLUM = "plum"
    BROWN = "brown"


@dataclass(frozen=True)
class Script:
    """A persistent script definition with triggers and ordered action nodes.

    ``id`` does not depend on the displayed name. ``automatic_enabled``
    controls automatic starts, while manual starts remain separate. An empty
    working directory asks the execution service for its managed default.
    """

    id: str
    name: str
    author: str
    created_at: datetime
    modified_at: datetime
    nodes: tuple[Node, ...]
    description: str = ""
    notes: str = ""
    working_directory: str = ""
    stop_on_error: bool = True
    automatic_enabled: bool = False
    provenance: Provenance | None = None
    icon: ScriptIcon | str = ScriptIcon.AUTOMATIC
    color: ScriptColor = ScriptColor.AUTOMATIC
    data_links: tuple[DataLink, ...] = ()
    field_bindings: tuple[FieldBinding, ...] = ()


@dataclass(frozen=True)
class Repository:
    """Shareable metadata stored in a repository’s ``repo.json`` file."""

    name: str
    created_at: datetime
    modified_at: datetime
    description: str = ""


@dataclass(frozen=True)
class Exchange:
    """A resource and any command or variable definitions selected for sharing.

    Dependency lists can be empty, so a valid template can require additional
    resources before it can be saved locally. No execution history is included.
    """

    resource: Variable | Command | Script
    commands: tuple[Command, ...] = ()
    variables: tuple[Variable, ...] = ()


@dataclass(frozen=True)
class SnapshotContext:
    """Snapshot ID, display data and catalogue-local incarnation token.

    The incarnation token distinguishes a recreated snapshot with the same ID.
    An empty token means identity is unavailable and cannot authorize access.
    """

    id: str
    name: str
    tags: tuple[str, ...] = ()
    incarnation_id: str = ""


@dataclass(frozen=True)
class Association:
    """A folder ID paired with the local path used by an installation."""

    folder_id: str
    path: str
    installation_id: str = ""


@dataclass(frozen=True)
class EventContext:
    """Information captured when an application operation emits an event.

    For duplication, ``source`` is the snapshot used by the filter and
    ``snapshot`` is the result. For deletion, snapshot metadata is captured
    before removal. Installation associations are the actual folder paths used.
    Backup deletion retains its ID and associated snapshot ID even when the
    snapshot metadata is no longer available.
    """

    event: EventType
    catalogue_id: str
    snapshot: SnapshotContext | None = None
    source: SnapshotContext | None = None
    associations: tuple[Association, ...] = ()
    backup_id: str = ""
    associated_snapshot_id: str = ""
    archive_path: str = ""
    script_chain: tuple[str, ...] = ()


class ExecutionStatus(StrEnum):
    """Overall state of a single run, independent of other runs."""

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class ActionStatus(StrEnum):
    """State of one action in a particular execution."""

    WAITING = "waiting"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class ActionResult:
    """The state, detail and output of a node in one execution.

    The recorded name belongs to the run and survives later script edits.
    """

    node_id: str
    node_name: str
    status: ActionStatus
    detail: str = ""
    output: str = ""


@dataclass(frozen=True)
class Execution:
    """A single local run and the definition captured when it started.

    Results belong to this execution, not to the editable script definition.
    Execution history and output are not included in exported definitions.
    """

    id: str
    script: Script
    trigger_id: str
    started_at: datetime
    status: ExecutionStatus = ExecutionStatus.RUNNING
    context: EventContext | None = None
    finished_at: datetime | None = None
    working_directory: str = ""
    results: tuple[ActionResult, ...] = ()


@dataclass(frozen=True)
class EventCapabilities:
    """Data an event is guaranteed to supply when checking trigger compatibility.

    A false ``live_snapshot`` means an action cannot assume the event still
    identifies an accessible snapshot; transient metadata may still be present.
    """

    live_snapshot: bool
    installation_associations: bool = False
    duplication_source: bool = False
    pre_deletion_snapshot: bool = False
    backup_archive: bool = False
    deleted_backup_identity: bool = False


EVENT_CAPABILITIES = {
    EventType.SNAPSHOT_INSTALLED: EventCapabilities(True, installation_associations=True),
    EventType.SNAPSHOT_CREATED: EventCapabilities(True),
    EventType.SNAPSHOT_EDITED: EventCapabilities(True),
    EventType.SNAPSHOT_DELETED: EventCapabilities(False, pre_deletion_snapshot=True),
    EventType.SNAPSHOT_DUPLICATED: EventCapabilities(True, duplication_source=True),
    EventType.LOCAL_FOLDERS_UPDATED: EventCapabilities(True),
    EventType.BACKUP_CREATED: EventCapabilities(True, backup_archive=True),
    EventType.BACKUP_DELETED: EventCapabilities(False, deleted_backup_identity=True),
}


def shared_variable(
    variable: Variable, *, include_value: bool = False, history_indices: tuple[int, ...] = ()
) -> Variable:
    """Produce a definition containing only explicitly selected values."""
    from dataclasses import replace

    if len(set(history_indices)) != len(history_indices) or any(
        type(i) is not int or i < 0 or i >= len(variable.history) for i in history_indices
    ):
        raise ValueError("Invalid history selection")
    selected = set(history_indices)
    return replace(
        variable,
        value=variable.value if include_value else None,
        history=tuple(entry for index, entry in enumerate(variable.history) if index in selected),
    )

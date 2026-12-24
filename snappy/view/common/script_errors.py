"""Turn script validation and persistence failures into actionable messages."""

from json import JSONDecodeError

from pylizlib.core.os.filesystem.locking import FileLockBusyError

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_journal import PendingTransactionError
from snappy.model.script_management.definition_store import (
    DefinitionRemovalBlocked,
    DefinitionUnavailableError,
    DefinitionValidationError,
    LocalEnvironmentRequired,
    RevisionConflict,
    SnapshotConflict,
    definition_key,
)
from snappy.model.script_management.repository_edits import RepositoryEditConflict
from snappy.model.script_management.validation import ScriptTemplateValidationError

_REASONS = {
    "Installation associations require an installation trigger": (
        "Choose a snapshot installation trigger or change the file location in the action."
    ),
    "Event snapshot requires an automatic trigger": (
        "Use an automatic trigger or select a specific snapshot in the action."
    ),
    "Event does not guarantee a live snapshot": (
        "Choose a trigger that provides an existing snapshot or select a snapshot in the action."
    ),
    "Configured snapshot requires the matching catalogue filter": (
        "Set the trigger to the same catalogue as the action's selected snapshot."
    ),
}

_FILE_ERRORS = {
    "Unsupported schema version": (
        "This file uses a script format this version of Snappy cannot read."
    ),
    "Unknown resource type or fields": (
        "Select a valid script or definition JSON exported by Snappy."
    ),
    "The file does not contain a shareable definition": (
        "Select a script or definition JSON exported by Snappy."
    ),
    "Invalid exchange file size or type": (
        "Select a regular Snappy JSON file within the import size limit."
    ),
    "Exchange file is too large": "The selected file is too large to import.",
    "Exchange file changed while reading": (
        "The selected file changed while Snappy was reading it. Select it again."
    ),
    "Exchange file changed after preview": (
        "The import file changed after review. Import it again to review the latest contents."
    ),
    "Invalid export destination": "Choose a writable folder and a valid filename for the export.",
    "Export destination changed after confirmation": (
        "The destination file changed after confirmation. Review the export destination again."
    ),
    "A required command definition is missing": (
        "A command used by this script is missing. Restore it or edit the action before exporting."
    ),
    "A required variable definition is missing": (
        "A variable used by a command is missing. Create it or remove it from "
        "the command before exporting."
    ),
    "Invalid script JSON": (
        "Snappy could not read this script file. Select an intact UTF-8 JSON export."
    ),
    "Unknown node type": (
        "A node in this file uses an action or trigger that this version of "
        "Snappy does not support."
    ),
    "Invalid exchange dependencies": (
        "The file has an invalid list of commands or variables. Export it again from Snappy."
    ),
    "Invalid exchange fields": (
        "The file is missing required sharing information. Export it again from Snappy."
    ),
    "Script is missing or unavailable": (
        "This script could not be opened. Refresh the Scripts page and check that it still exists."
    ),
    "Command is missing or unavailable": (
        "A command used by this script is unavailable. Check its actions and "
        "Manage commands before running it again."
    ),
    "Variable is missing or unavailable": (
        "A variable used by this script is unavailable. Check its commands and "
        "Manage variables before running it again."
    ),
    "Invalid alert message": "Enter a message or insert a linked output.",
    "Invalid node name": "Enter a name for the trigger or action.",
    "Invalid regex": "Correct the regular expression in the action and try again.",
    "Expected a relative file path": "Enter a path relative to the selected folder.",
    "Expected an absolute local path": "Choose a local file or enter its full path.",
    "Selected catalogue is required": "Choose a catalogue for this trigger.",
    "Snapshot IDs require a selected catalogue": (
        "Choose a specific catalogue before choosing snapshots."
    ),
    "Configured target needs catalogue and snapshot": (
        "Choose both a catalogue and a snapshot for the action."
    ),
    "File target is required": "Choose the file this action should change.",
    "Folder reference is required": "Choose the snapshot folder that contains the file.",
    "Invalid timeout": "Enter a command timeout of at least one second.",
    "Invalid output encoding": "Choose a supported encoding for the command output.",
    "Invalid variable key": (
        "Use letters, numbers and underscores for the variable name. "
        "Start with a letter or underscore."
    ),
    "Only one manual trigger is allowed": "Keep one manual trigger and remove the duplicate.",
    "Invalid name": "Enter a name and remove any invalid characters.",
}


def unavailable_definition_detail(item):
    """Describe an unavailable resource using its file location."""
    reason = {
        "JSONDecodeError": tr("Invalid definition JSON"),
        "ValueError": tr("Invalid definition file"),
        "recovery_required": tr("Definition requires recovery"),
        "unavailable_command": tr("A required command is unavailable"),
    }.get(item.reason, item.reason)
    return f"{item.filename} — {reason}"


def describe_script_error(error, *, resource=None, resources=()):
    """Describe all reported problems using display names where available."""
    if isinstance(error, (DefinitionValidationError, ScriptTemplateValidationError)):
        resources = tuple(resources)
        by_id = {
            (type(item), item.key if isinstance(item, d.Variable) else item.id): item
            for item in resources
        }
        if isinstance(error, DefinitionValidationError):
            if resource is None or definition_key(resource) != error.key:
                resource = next(
                    (item for item in resources if definition_key(item) == error.key), None
                )
        nodes = (
            {node.id: node.name for node in resource.nodes}
            if isinstance(resource, d.Script)
            else {}
        )
        lines = [_describe_problem(problem, nodes, by_id) for problem in error.problems]
        return "\n".join(f"• {line}" for line in dict.fromkeys(lines))
    if isinstance(error, (RevisionConflict, SnapshotConflict, RepositoryEditConflict)):
        return tr(
            (
                "This definition or one of its dependencies changed elsewhere. Reopen "
                "it to review the latest version before saving again."
            )
        )
    if isinstance(error, LocalEnvironmentRequired):
        return tr(
            (
                "Snappy could not check the local shells or catalogues. Reopen the "
                "Scripts page and try again."
            )
        )
    if isinstance(error, DefinitionRemovalBlocked):
        return (
            tr("Removal blocked. Dependencies of unavailable definitions cannot be checked.")
            + "\n\n"
            + "\n".join(unavailable_definition_detail(item) for item in error.unavailable)
        )
    if isinstance(error, DefinitionUnavailableError):
        return tr(
            (
                "A saved definition is unavailable. Reopen the Scripts page and check "
                "the affected script or dependency before trying again."
            )
        )
    if isinstance(error, FileLockBusyError):
        return tr(
            ("Another operation is using the script files. Wait for it to finish, then try again.")
        )
    if isinstance(error, JSONDecodeError):
        return tr(
            ("This file is not valid JSON. Select an intact Snappy export or correct line {line}."),
            line=error.lineno,
        )
    if isinstance(error, PermissionError):
        return tr(
            (
                "Snappy does not have permission to access a required file. Check the "
                "file or folder permissions and try again."
            )
        )
    if isinstance(error, FileNotFoundError):
        return tr(
            ("A required file could not be found. Check the selected file or folder and try again.")
        )
    if isinstance(error, PendingTransactionError):
        return tr(
            (
                "Snappy could not confirm the save. Reopen the Scripts page to let it "
                "recover the pending changes before retrying."
            )
        )
    if isinstance(error, OSError):
        return tr(
            (
                "Snappy could not read or write a required file. Check the location "
                "and available space, then try again."
            )
        )
    message = str(error)
    if message.startswith("Invalid fields for ") or message.startswith("Expected "):
        return tr(
            ("The file contains missing or invalid fields. Select a fresh JSON export from Snappy.")
        )
    return tr(_FILE_ERRORS.get(message, message)) or tr(
        "Snappy could not complete the operation. Try again."
    )


def _describe_problem(problem, nodes, resources):
    detail = problem.detail
    node = nodes.get(problem.node_id, problem.node_id)
    trigger = nodes.get(problem.trigger_id, problem.trigger_id)
    command = resources.get((d.Command, problem.resource))
    command_name = command.name if command else problem.resource

    match problem.code:
        case "missing_trigger":
            return tr("Add at least one trigger with Add trigger to choose how the script starts.")
        case "missing_action":
            return tr("Add at least one action with Add action to choose what the script does.")
        case "working_directory":
            return tr("Choose a working folder with Choose folder, or select Automatic folder.")
        case "missing_command":
            return tr(
                (
                    "Action “{node}” refers to a missing command ({reference}). Edit the "
                    "action and select an available command."
                ),
                node=node,
                reference=detail,
            )
        case "missing_variable":
            return tr(
                (
                    "Command “{command}” uses the missing variable “{variable}”. Create it "
                    "in Manage variables or update the command."
                ),
                command=command_name,
                variable=detail,
            )
        case "missing_value":
            return tr(
                "Variable “{variable}” has no value. Set its value in Manage variables.",
                variable=problem.resource,
            )
        case "missing_catalogue":
            return tr(
                (
                    "Node “{node}” refers to a catalogue that is unavailable on this "
                    "computer ({reference}). Edit the node and choose a local catalogue."
                ),
                node=node,
                reference=detail,
            )
        case "missing_snapshot":
            return tr(
                (
                    "Node “{node}” refers to a snapshot that is unavailable on this "
                    "computer ({reference}). Edit the node and choose an available "
                    "snapshot."
                ),
                node=node,
                reference=detail,
            )
        case "shell_path":
            return tr(
                (
                    "Command “{command}” has an invalid shell path. Open Manage commands "
                    "and select a configured shell."
                ),
                command=command_name,
            )
        case "shell_unavailable":
            return tr(
                (
                    "The shell for command “{command}” is unavailable on this computer. "
                    "Open Manage commands and choose a local shell."
                ),
                command=command_name,
            )
        case "incompatible_trigger":
            return tr(
                "Action “{node}” is incompatible with trigger “{trigger}”. {reason}",
                node=node,
                trigger=trigger,
                reason=tr(_REASONS.get(detail, detail)),
            )
        case _:
            return tr(detail)

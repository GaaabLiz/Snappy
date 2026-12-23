"""Presentation of the available script actions."""

import json

from qfluentwidgets import FluentIcon

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d

ACTION_CHOICES = (
    (d.ExtractZip, FluentIcon.FOLDER, "ZIP extraction", "Extracts a ZIP file into a local folder."),
    (d.ShowAlert, FluentIcon.INFO, "Show alert", "Displays a message in Snappy."),
    (d.RunCommand, FluentIcon.COMMAND_PROMPT, "Run command", "Runs a reusable command."),
    (d.ReplaceText, FluentIcon.EDIT, "Replace text", "Finds and replaces text in a file."),
    (
        d.ReplaceRegex,
        FluentIcon.CODE,
        "Replace text with regex",
        "Finds and replaces a regular expression.",
    ),
    (d.SetIni, FluentIcon.DOCUMENT, "Set INI value", "Sets a key in an INI file."),
    (d.SetJson, FluentIcon.CODE, "Set JSON value", "Sets a key in a JSON file."),
    (
        d.InstallSnapshot,
        FluentIcon.DOWNLOAD,
        "Install snapshot",
        "Installs a snapshot from the current catalogue.",
    ),
    (
        d.ReplaceLocalEntry,
        FluentIcon.COPY,
        "Replace file or folder",
        "Copies one file or folder to a destination, replacing it in full.",
    ),
    (d.CreateBackup, FluentIcon.SAVE, "Create backup", "Backs up a snapshot or a local folder."),
)


def action_type_label(node: d.Action) -> str:
    """Return the translated action type shown on script cards."""
    return tr(
        next((title for cls, _, title, _ in ACTION_CHOICES if isinstance(node, cls)), "Action")
    )


def action_icon(node: d.Action):
    """Return the Fluent icon associated with an action definition."""
    return next(
        (icon for cls, icon, _, _ in ACTION_CHOICES if isinstance(node, cls)), FluentIcon.CODE
    )


def action_summary(node: d.Action, commands: dict[str, d.Command] | None = None) -> str:
    """Return a short, readable summary of the action's configured values."""
    commands = commands or {}
    if node.description.strip():
        return node.description.strip()
    if isinstance(node, d.ShowAlert):
        return _compact(node.message)
    if isinstance(node, d.RunCommand):
        command = commands.get(node.command_id)
        return command.name if command is not None else node.command_id
    if isinstance(node, (d.ReplaceText, d.ReplaceRegex)):
        path = node.target.path if node.target else ""
        needle = node.find if isinstance(node, d.ReplaceText) else node.pattern
        return _compact(f"{path}  ·  {needle} → {node.replacement}")
    if isinstance(node, d.SetIni):
        path = node.target.path if node.target else ""
        return _compact(f"{path}  ·  [{node.section}] {node.key}={node.value}")
    if isinstance(node, d.SetJson):
        path = node.target.path if node.target else ""
        value = json.dumps(node.value, ensure_ascii=False)
        return _compact(f"{path}  ·  {node.key}={value}")
    if isinstance(node, d.ExtractZip):
        return node.archive or node.custom_directory or tr("Working directory")
    if isinstance(node, d.InstallSnapshot):
        return node.snapshot_id
    if isinstance(node, d.ReplaceLocalEntry):
        return _compact(f"{node.relative_path} → {node.destination}") if node.relative_path else ""
    if isinstance(node, d.CreateBackup):
        if node.source is d.TargetSource.LOCAL_FOLDER:
            return _compact(node.local_folder)
        source = tr(node.source.value.replace("_", " ").capitalize())
        backup_type = tr(node.backup_type.value.replace("_", " ").capitalize())
        return _compact(f"{source}  ·  {backup_type}  ·  {node.catalogue_id} {node.snapshot_id}")
    return tr("Action")


def _compact(value: str) -> str:
    value = value.strip(" ·")
    return value if len(value) <= 120 else value[:117].rstrip() + "…"

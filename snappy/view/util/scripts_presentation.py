"""Labels and icons shared by the scripts interface."""

from qfluentwidgets import FluentIcon

from snappy.application.i18n import tr
from snappy.model.script_management.domain import CreateBackup, ReplaceText, Script, Trigger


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
            return tr("Replace text in a file")
        if isinstance(script.action, CreateBackup):
            return tr("Create snapshot backup")
        return tr("Shell commands")

    @staticmethod
    def script_icon(action) -> FluentIcon:
        if isinstance(action, ReplaceText) or action == "Replace text in a file":
            return FluentIcon.FONT
        if isinstance(action, CreateBackup) or action == "Create snapshot backup":
            return FluentIcon.ZIP_FOLDER
        return FluentIcon.CODE

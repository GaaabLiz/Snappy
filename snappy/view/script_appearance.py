"""Stable script appearance choices backed by Fluent icons and theme colors."""

from qfluentwidgets import FluentIcon

from snappy.application.palette import AppColor
from snappy.domain import script_definitions as d

SCRIPT_ICONS = {
    d.ScriptIcon.AUTOMATIC: ("Automatic", FluentIcon.EDIT),
    d.ScriptIcon.SCRIPT: ("Script", FluentIcon.CODE),
    d.ScriptIcon.PLAY: ("Play", FluentIcon.PLAY),
    d.ScriptIcon.BACKUP: ("Backup", FluentIcon.ZIP_FOLDER),
    d.ScriptIcon.TERMINAL: ("Terminal", FluentIcon.COMMAND_PROMPT),
    d.ScriptIcon.FILE: ("File", FluentIcon.DOCUMENT),
    d.ScriptIcon.FOLDER: ("Folder", FluentIcon.FOLDER),
    d.ScriptIcon.SETTINGS: ("Settings", FluentIcon.SETTING),
    d.ScriptIcon.CLOCK: ("Clock", FluentIcon.HISTORY),
}

# Keep the original identifiers for their matching icons so existing scripts
# still select the same entry in the expanded catalogue.
_known_icons = {
    glyph for key, (_, glyph) in SCRIPT_ICONS.items() if key is not d.ScriptIcon.AUTOMATIC
}
SCRIPT_ICONS.update(
    {
        f"fluent:{icon.name}": (icon.name.replace("_", " ").title(), icon)
        for icon in sorted(FluentIcon, key=lambda member: member.name)
        if icon not in _known_icons
    }
)

SCRIPT_COLORS = {
    d.ScriptColor.AUTOMATIC: ("Automatic", AppColor.SCRIPT_NEUTRAL),
    d.ScriptColor.TEAL: ("Teal", AppColor.SCRIPT_TEAL),
    d.ScriptColor.BLUE: ("Blue", AppColor.SCRIPT_BLUE),
    d.ScriptColor.PURPLE: ("Purple", AppColor.SCRIPT_PURPLE),
    d.ScriptColor.AMBER: ("Amber", AppColor.SCRIPT_AMBER),
    d.ScriptColor.GREEN: ("Green", AppColor.SCRIPT_GREEN),
    d.ScriptColor.ROSE: ("Rose", AppColor.SCRIPT_ROSE),
    d.ScriptColor.RED: ("Red", AppColor.SCRIPT_RED),
    d.ScriptColor.INDIGO: ("Indigo", AppColor.SCRIPT_INDIGO),
    d.ScriptColor.CYAN: ("Cyan", AppColor.SCRIPT_CYAN),
    d.ScriptColor.SLATE: ("Slate", AppColor.SCRIPT_NEUTRAL),
    d.ScriptColor.ORANGE: ("Orange", AppColor.SCRIPT_ORANGE),
    d.ScriptColor.LIME: ("Lime", AppColor.SCRIPT_LIME),
    d.ScriptColor.PLUM: ("Plum", AppColor.SCRIPT_PLUM),
    d.ScriptColor.BROWN: ("Brown", AppColor.SCRIPT_BROWN),
}

_TRIGGER_COLORS = {
    d.EventType.SNAPSHOT_INSTALLED: AppColor.SCRIPT_BLUE,
    d.EventType.SNAPSHOT_CREATED: AppColor.SCRIPT_TEAL,
    d.EventType.SNAPSHOT_EDITED: AppColor.SCRIPT_AMBER,
    d.EventType.SNAPSHOT_DELETED: AppColor.SCRIPT_RED,
    d.EventType.SNAPSHOT_DUPLICATED: AppColor.SCRIPT_INDIGO,
    d.EventType.LOCAL_FOLDERS_UPDATED: AppColor.SCRIPT_GREEN,
    d.EventType.BACKUP_CREATED: AppColor.SCRIPT_CYAN,
    d.EventType.BACKUP_DELETED: AppColor.SCRIPT_ROSE,
}


def script_appearance(script: d.Script) -> tuple[FluentIcon, AppColor]:
    icon, color = _automatic_appearance(script)
    if script.icon != d.ScriptIcon.AUTOMATIC and script.icon in SCRIPT_ICONS:
        icon = SCRIPT_ICONS[script.icon][1]
    if script.color is not d.ScriptColor.AUTOMATIC:
        color = SCRIPT_COLORS[script.color][1]
    return icon, color


def _automatic_appearance(script: d.Script) -> tuple[FluentIcon, AppColor]:
    automatic = next((node for node in script.nodes if isinstance(node, d.AutomaticTrigger)), None)
    color = (
        _TRIGGER_COLORS.get(automatic.event, AppColor.SCRIPT_NEUTRAL)
        if automatic is not None
        else AppColor.SCRIPT_NEUTRAL
    )
    actions = tuple(node for node in script.nodes if isinstance(node, d.Action))
    first = actions[0] if actions else None
    if isinstance(first, d.CreateBackup):
        return FluentIcon.ZIP_FOLDER, color
    if isinstance(first, d.ReplaceRegex):
        return FluentIcon.FILTER, color
    if isinstance(first, d.ReplaceText):
        return FluentIcon.FONT, color
    if isinstance(first, d.SetIni):
        return FluentIcon.SETTING, color
    if isinstance(first, d.SetJson):
        return FluentIcon.CODE, color
    if isinstance(first, d.RunCommand):
        return FluentIcon.COMMAND_PROMPT, AppColor.SCRIPT_PURPLE
    return FluentIcon.EDIT, color

"""Select and render the icon and accent color of a script."""

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import FluentIcon, IconWidget, qconfig

from snappy.application.palette import AppColor
from snappy.model.script_management.domain import (
    CreateBackup,
    IniReplacement,
    JsonReplacement,
    LiteralReplacement,
    RegexReplacement,
    ReplaceLocation,
    ReplaceText,
    Script,
    Trigger,
)


@dataclass(frozen=True)
class ScriptAppearance:
    icon: FluentIcon
    color: AppColor


class ScriptAppearanceResolver:
    _TRIGGER_COLORS = {
        None: AppColor.SCRIPT_NEUTRAL,
        Trigger.SNAPSHOT_INSTALLED: AppColor.SCRIPT_BLUE,
        Trigger.SNAPSHOT_CREATED: AppColor.SCRIPT_TEAL,
        Trigger.SNAPSHOT_EDITED: AppColor.SCRIPT_AMBER,
        Trigger.SNAPSHOT_DELETED: AppColor.SCRIPT_RED,
        Trigger.SNAPSHOT_DUPLICATED: AppColor.SCRIPT_INDIGO,
        Trigger.LOCAL_FOLDERS_UPDATED: AppColor.SCRIPT_GREEN,
        Trigger.BACKUP_CREATED: AppColor.SCRIPT_CYAN,
        Trigger.BACKUP_DELETED: AppColor.SCRIPT_ROSE,
    }
    _REPLACEMENT_ICONS = {
        LiteralReplacement: (FluentIcon.FONT, FluentIcon.PENCIL_INK, FluentIcon.EDIT),
        RegexReplacement: (FluentIcon.FILTER, FluentIcon.SEARCH_MIRROR, FluentIcon.ZOOM),
        IniReplacement: (FluentIcon.SETTING, FluentIcon.DOCUMENT, FluentIcon.QUICK_NOTE),
        JsonReplacement: (FluentIcon.EMBED, FluentIcon.CODE, FluentIcon.DEVELOPER_TOOLS),
    }
    _REGEX_ALL_ICONS = (FluentIcon.SEARCH, FluentIcon.ZOOM_IN, FluentIcon.FIT_PAGE)
    _LOCATION_INDEX = {
        ReplaceLocation.LOCAL: 0,
        ReplaceLocation.TRIGGER: 1,
        ReplaceLocation.SNAPSHOT: 2,
    }
    _BACKUP_ICONS = {
        (False, False): FluentIcon.SAVE_COPY,
        (False, True): FluentIcon.SAVE,
        (True, False): FluentIcon.ZIP_FOLDER,
        (True, True): FluentIcon.FOLDER_ADD,
    }

    @classmethod
    def resolve(cls, action, trigger: Trigger | None = None) -> ScriptAppearance:
        if isinstance(action, Script):
            return cls.resolve(action.action, action.trigger)
        accent = cls._TRIGGER_COLORS[trigger]
        if isinstance(action, ReplaceText):
            icons = (
                cls._REGEX_ALL_ICONS
                if isinstance(action.rule, RegexReplacement) and not action.rule.first_only
                else cls._REPLACEMENT_ICONS[type(action.rule)]
            )
            icon = icons[cls._LOCATION_INDEX[action.location]]
            return ScriptAppearance(icon, accent)
        if isinstance(action, CreateBackup):
            return ScriptAppearance(
                cls._BACKUP_ICONS[action.local, bool(action.snapshot_id)], accent
            )
        if action == "Replace text in a file":
            return ScriptAppearance(FluentIcon.FONT, accent)
        if action == "Create snapshot backup":
            return ScriptAppearance(FluentIcon.ZIP_FOLDER, accent)
        return ScriptAppearance(FluentIcon.COMMAND_PROMPT, AppColor.SCRIPT_PURPLE)


class ScriptIconTile(QWidget):
    def __init__(self, appearance: ScriptAppearance, size: int, glyph_size: int, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("scriptIconTile")
        self.setFixedSize(size, size)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.glyph = IconWidget(appearance.icon, self)
        self.glyph.setFixedSize(glyph_size, glyph_size)
        layout.addWidget(self.glyph, alignment=Qt.AlignmentFlag.AlignCenter)
        qconfig.themeChanged.connect(self._apply_theme)
        self.set_appearance(appearance)

    def set_appearance(self, appearance: ScriptAppearance):
        self.appearance = appearance
        self._apply_theme()

    def _apply_theme(self):
        color = self.appearance.color.color()
        self.glyph.setIcon(self.appearance.icon.icon(color=color))
        self.setStyleSheet(
            "QWidget#scriptIconTile { border-radius: 8px; "
            f"background: rgba({color.red()}, {color.green()}, {color.blue()}, 38); }}"
        )

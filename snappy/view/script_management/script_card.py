"""Show a script's settings and actions in a Fluent card."""

from collections.abc import Mapping
from html import escape
from pathlib import Path

from pylizlib.core.os.snap import Snapshot
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    IconWidget,
    InfoBadge,
    SimpleCardWidget,
    StrongBodyLabel,
    TransparentToolButton,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import CreateBackup, ReplaceText, Script
from snappy.view.script_management.wizard import TRIGGER_NAMES, action_name


class ScriptCard(SimpleCardWidget):
    run_requested = Signal(str)
    edit_requested = Signal(str)
    remove_requested = Signal(str)

    def __init__(
        self,
        script: Script,
        commands: Mapping[str, str],
        snapshots: Mapping[str, Snapshot],
        parent: QWidget,
    ):
        super().__init__(parent)
        self.script = script
        self.setBorderRadius(8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 14, 14, 14)
        row.setSpacing(14)

        icon = IconWidget(self._action_icon(), self)
        icon.setFixedSize(21, 21)
        row.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)

        content = QVBoxLayout()
        content.setSpacing(5)
        content.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.title = StrongBodyLabel(script.name, self)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        mode = tr(TRIGGER_NAMES[script.trigger]) if script.trigger else tr("Manually")
        content.addWidget(self.title)
        content.addWidget(self._caption(f"{action_name(script)}  ·  {mode}"))
        for label, value in self._details(commands, snapshots):
            content.addWidget(self._caption(f"{label}  ·  {value}"))
        row.addLayout(content, 1)

        controls = QVBoxLayout()
        controls.setSpacing(6)
        badge = (
            InfoBadge.success(tr("Enabled"), parent=self)
            if script.enabled
            else InfoBadge.info(tr("Disabled"), parent=self)
        )
        badge.setContentsMargins(8, 3, 8, 3)
        controls.addWidget(badge, alignment=Qt.AlignmentFlag.AlignRight)
        buttons = QHBoxLayout()
        buttons.setSpacing(3)
        self.run_button = self._button(FluentIcon.PLAY, tr("Run script"), self.run_requested)
        self.edit_button = self._button(FluentIcon.EDIT, tr("Edit script"), self.edit_requested)
        self.remove_button = self._button(
            FluentIcon.DELETE, tr("Remove script"), self.remove_requested
        )
        for button in (self.run_button, self.edit_button, self.remove_button):
            buttons.addWidget(button)
        controls.addLayout(buttons)
        controls.addStretch()
        row.addLayout(controls)
        self.set_running(False)

    def _action_icon(self) -> FluentIcon:
        if isinstance(self.script.action, ReplaceText):
            return FluentIcon.EDIT
        if isinstance(self.script.action, CreateBackup):
            return FluentIcon.SAVE
        return FluentIcon.COMMAND_PROMPT

    def _caption(self, text: str) -> CaptionLabel:
        label = CaptionLabel(text, self)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setTextColor(QColor("#5c5c5c"), QColor("#c8c8c8"))
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        label.setWordWrap(True)
        label.setToolTip(f"<qt>{escape(text)}</qt>")
        return label

    def _details(
        self, commands: Mapping[str, str], snapshots: Mapping[str, Snapshot]
    ) -> list[tuple[str, str]]:
        script = self.script
        action = script.action
        snapshot = snapshots.get(script.snapshot_id)
        details = []
        if isinstance(action, ReplaceText):
            path = action.path
            if script.trigger and snapshot is not None:
                for folder in snapshot.directories:
                    if folder.folder_id == action.folder_id:
                        path = str(Path(folder.original_path) / path)
                        break
            details.append((tr("File"), path))
        elif isinstance(action, CreateBackup):
            target = snapshots.get(action.snapshot_id)
            name = target.name if target else action.snapshot_id or tr("Snapshot from the trigger")
            source = tr("Local folders") if action.local else tr("Stored snapshot")
            details.extend(((tr("Snapshot"), name), (tr("Backup source"), source)))
        else:
            # Show command names, without exposing the shell text or variable values.
            names = [commands.get(key, key) for key in action.command_ids]
            sequence = " → ".join(names[:4])
            if len(names) > 4:
                sequence += " " + tr("and {count} more", count=len(names) - 4)
            details.extend(
                (
                    (tr("Command sequence"), sequence),
                    (
                        tr("Working directory"),
                        action.working_directory or tr("Snappy Scripts folder"),
                    ),
                )
            )
        if script.trigger and script.snapshot_id:
            details.append(
                (tr("Snapshot filter"), snapshot.name if snapshot else script.snapshot_id)
            )
        if script.catalogue_path:
            details.append((tr("Catalogue"), script.catalogue_path))
        return details

    def _button(self, icon: FluentIcon, title: str, signal) -> TransparentToolButton:
        button = TransparentToolButton(icon, self)
        button.setFixedSize(32, 32)
        button.setAccessibleName(f"{title} · {self.script.name}")
        button.setToolTip(title)
        button.clicked.connect(lambda: signal.emit(self.script.id))
        return button

    def set_running(self, running: bool):
        script = self.script
        self.run_button.setEnabled(script.trigger is None and script.enabled and not running)
        if script.trigger is not None:
            hint = tr("This script runs on its trigger.")
        elif not script.enabled:
            hint = tr("This script is disabled.")
        elif running:
            hint = tr("A script is already running.")
        else:
            hint = tr("Run script")
        self.run_button.setToolTip(hint)

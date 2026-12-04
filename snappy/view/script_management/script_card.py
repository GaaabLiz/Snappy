"""Show a script's settings and actions in a Fluent card."""

from collections.abc import Mapping
from html import escape
from pathlib import Path

from pylizlib.core.os.snap import Snapshot
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    IconWidget,
    InfoBadge,
    SimpleCardWidget,
    StrongBodyLabel,
    TransparentToolButton,
    isDarkTheme,
    setFont,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import CreateBackup, ReplaceText, Script
from snappy.view.script_management.wizard import TRIGGER_NAMES, action_name


class _TileValue(QWidget):
    def __init__(self, value: str, parent: QWidget):
        super().__init__(parent)
        self.value = value
        self.setAccessibleName(value)
        setFont(self, 13, QFont.Weight.DemiBold)
        self.setFixedHeight(self.fontMetrics().height() + 2)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def paintEvent(self, e):
        painter = QPainter(self)
        painter.setPen(QColor("#f5f5f5" if isDarkTheme() else "#202020"))
        text = self.fontMetrics().elidedText(self.value, Qt.TextElideMode.ElideMiddle, self.width())
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter, text)
        painter.end()


class _DetailTile(SimpleCardWidget):
    def __init__(self, label: str, value: str, parent: QWidget):
        super().__init__(parent)
        self.setBorderRadius(6)
        self.setToolTip(f"<qt>{escape(label)}<br>{escape(value)}</qt>")
        row = QVBoxLayout(self)
        row.setContentsMargins(9, 5, 9, 5)
        row.setSpacing(2)
        caption = CaptionLabel(label, self)
        caption.setTextColor(QColor("#5c5c5c"), QColor("#c8c8c8"))
        row.addWidget(caption)
        row.addWidget(_TileValue(value, self))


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
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 10)
        layout.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(9)

        icon_tile = SimpleCardWidget(self)
        icon_tile.setBorderRadius(6)
        icon_tile.setFixedSize(34, 34)
        icon_layout = QHBoxLayout(icon_tile)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon = IconWidget(self._action_icon(), icon_tile)
        icon.setFixedSize(19, 19)
        icon_layout.addWidget(icon, alignment=Qt.AlignmentFlag.AlignCenter)
        row.addWidget(icon_tile)

        identity = QVBoxLayout()
        identity.setSpacing(1)
        self.title = StrongBodyLabel(script.name, self)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        identity.addWidget(self.title)
        identity.addWidget(CaptionLabel(action_name(script), self))
        row.addLayout(identity, 1)

        badge = (
            InfoBadge.success(tr("Enabled"), parent=self)
            if script.enabled
            else InfoBadge.info(tr("Disabled"), parent=self)
        )
        badge.setContentsMargins(7, 2, 7, 2)
        row.addWidget(badge)
        self.run_button = self._button(FluentIcon.PLAY, tr("Run script"), self.run_requested)
        self.edit_button = self._button(FluentIcon.EDIT, tr("Edit script"), self.edit_requested)
        self.remove_button = self._button(
            FluentIcon.DELETE, tr("Remove script"), self.remove_requested
        )
        for button in (self.run_button, self.edit_button, self.remove_button):
            row.addWidget(button)
        layout.addLayout(row)

        self._grid = QGridLayout()
        self._grid.setSpacing(6)
        mode = tr(TRIGGER_NAMES[script.trigger]) if script.trigger else tr("Manually")
        details = [(tr("Launch"), mode), *self._details(commands, snapshots)]
        self._tiles = [_DetailTile(label, value, self) for label, value in details]
        self._columns = 0
        self._reflow = QTimer(self)
        self._reflow.setSingleShot(True)
        self._reflow.timeout.connect(self._layout_tiles)
        layout.addLayout(self._grid)
        self._layout_tiles()
        self.set_running(False)

    def _layout_tiles(self):
        count = len(self._tiles)
        columns = min(count, 2 if self.width() < 610 else 4)
        if columns == self._columns:
            return
        self._columns = columns
        for column in range(count):
            self._grid.setColumnStretch(column, int(column < columns))
        for index, tile in enumerate(self._tiles):
            self._grid.addWidget(tile, index // columns, index % columns)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._reflow.start(0)

    def _action_icon(self) -> FluentIcon:
        if isinstance(self.script.action, ReplaceText):
            return FluentIcon.FONT
        if isinstance(self.script.action, CreateBackup):
            return FluentIcon.ZIP_FOLDER
        return FluentIcon.CODE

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
        button.setFixedSize(28, 28)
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

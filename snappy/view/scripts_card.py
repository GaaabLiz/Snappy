"""Show a script's settings and actions in a Fluent card."""

from collections.abc import Mapping

from pylizlib.core.os.snap import Snapshot
from PySide6.QtCore import (
    QDateTime,
    QElapsedTimer,
    QLocale,
    QPoint,
    QRectF,
    QSignalBlocker,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    HorizontalSeparator,
    InfoBadge,
    PushButton,
    RoundMenu,
    SimpleCardWidget,
    StrongBodyLabel,
    SwitchButton,
    TransparentToolButton,
    themeColor,
)
from qfluentwidgets.components.settings.expand_setting_card import ExpandButton

from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.model.script_management.domain import (
    CreateBackup,
    ReplaceLocation,
    ReplaceText,
    RunCommands,
    Script,
)
from snappy.view.util.scripts_appearance import ScriptAppearanceResolver, ScriptIconTile
from snappy.view.util.scripts_presentation import ScriptPresentation


class ScriptCard(SimpleCardWidget):
    run_requested = Signal(str)
    stop_requested = Signal(str)
    monitor_requested = Signal(str)
    enabled_requested = Signal(str, bool)
    edit_requested = Signal(str)
    remove_requested = Signal(str)
    latest_requested = Signal(str)
    export_requested = Signal(str)

    def __init__(
        self,
        script: Script,
        commands: Mapping[str, str],
        snapshots: Mapping[str, Snapshot],
        parent: QWidget,
        last_execution: str | None = None,
    ):
        super().__init__(parent)
        self.script = script
        self._running_here = False
        self._border_clock = QElapsedTimer()
        self._border_timer = QTimer(self)
        self._border_timer.setInterval(16)
        self._border_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._border_timer.timeout.connect(self._update_border)
        self._border_bounds = QRectF()
        self._border_path = QPainterPath()
        self._border_length = 0.0
        self.setBorderRadius(8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addStretch(1)
        layout.addSpacing(10)
        row = QHBoxLayout()
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(9)

        row.addWidget(ScriptIconTile(ScriptAppearanceResolver.resolve(script), 44, 20, self))

        identity = QVBoxLayout()
        identity.setContentsMargins(0, 0, 0, 0)
        identity.setSpacing(1)
        self.title = StrongBodyLabel(script.name, self)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        identity.addWidget(self.title)
        if script.trigger is not None:
            subtitle = tr(ScriptPresentation.TRIGGER_NAMES[script.trigger])
        elif isinstance(script.action, RunCommands):
            subtitle = tr("Custom CLI script")
        else:
            subtitle = ScriptPresentation.action_name(script)
        self.subtitle = CaptionLabel(subtitle, self)
        identity.addWidget(self.subtitle)
        row.addLayout(identity, 1)

        self.enable_switch: SwitchButton | None = None
        if script.trigger is not None:
            badge = (
                InfoBadge.success(tr("Enabled"), parent=self)
                if script.enabled
                else InfoBadge.info(tr("Disabled"), parent=self)
            )
            badge.setContentsMargins(7, 2, 7, 2)
            row.addWidget(badge)
            self.enable_switch = SwitchButton(self)
            self.enable_switch.label.hide()
            switch_name = tr("Enable this script")
            self.enable_switch.setToolTip(switch_name)
            self.enable_switch.indicator.setAccessibleName(f"{switch_name} · {script.name}")
            self.enable_switch.setChecked(script.enabled)
            self.enable_switch.checkedChanged.connect(
                lambda checked: self.enabled_requested.emit(script.id, checked)
            )
            row.addWidget(self.enable_switch)
        self.monitor_button = PushButton(FluentIcon.VIEW, tr("Monitor"), self)
        self.monitor_button.clicked.connect(lambda: self.monitor_requested.emit(script.id))
        row.addWidget(self.monitor_button)
        self.stop_button = self._button(FluentIcon.CANCEL, tr("Stop script"), self.stop_requested)
        self.stop_button.setIcon(self._stop_icon())
        row.addWidget(self.stop_button)
        self.run_button = self._button(FluentIcon.PLAY, tr("Run script"), self.run_requested)
        self.run_button.pressed.connect(lambda: self.expand_button.setChecked(False))
        row.addWidget(self.run_button)
        self.options_button = TransparentToolButton(FluentIcon.MORE, self)
        self.options_button.setFixedSize(28, 28)
        self.options_button.setAccessibleName(tr("Script options"))
        self.options_button.setToolTip(tr("Script options"))
        self.options_menu = RoundMenu(parent=self)
        self.edit_action = Action(FluentIcon.EDIT, tr("Edit script"), self)
        self.remove_action = Action(FluentIcon.DELETE, tr("Remove script"), self)
        latest = Action(FluentIcon.HISTORY, tr("View latest execution"), self)
        export = Action(FluentIcon.SHARE, tr("Export script"), self)
        self.edit_action.triggered.connect(lambda: self.edit_requested.emit(self.script.id))
        self.remove_action.triggered.connect(lambda: self.remove_requested.emit(self.script.id))
        latest.triggered.connect(lambda: self.latest_requested.emit(self.script.id))
        export.triggered.connect(lambda: self.export_requested.emit(self.script.id))
        self.options_menu.addActions([self.edit_action, self.remove_action])
        self.options_menu.addSeparator()
        self.options_menu.addActions([latest, export])
        self.options_button.clicked.connect(self._show_options)
        row.addWidget(self.options_button)
        self.expand_button = ExpandButton(self)
        # Bind the arrow rotation to the checked state, including programmatic changes.
        self.expand_button.clicked.disconnect()
        self.expand_button.setCheckable(True)
        self.expand_button.toggled.connect(self._show_details)
        row.addWidget(self.expand_button)
        layout.addLayout(row)

        self.details = QWidget(self)
        vertical = QVBoxLayout(self.details)
        vertical.setContentsMargins(0, 8, 0, 1)
        vertical.setSpacing(9)
        vertical.addWidget(HorizontalSeparator(self.details))
        grid = QGridLayout()
        grid.setContentsMargins(20, 0, 20, 2)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(7)
        grid.setColumnStretch(1, 1)
        fields = [
            (tr("Action"), ScriptPresentation.action_name(script)),
            *self._details(commands, snapshots),
            (tr("Last execution"), self._format_last_execution(last_execution)),
        ]
        for index, (label, text) in enumerate(fields):
            heading = StrongBodyLabel(label, self.details)
            heading.setTextColor(*AppColor.MUTED_LABEL.pair())
            value = BodyLabel(text, self.details)
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            value.setWordWrap(True)
            grid.addWidget(heading, index, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(value, index, 1)
        vertical.addLayout(grid)
        layout.addWidget(self.details)
        layout.addSpacing(10)
        layout.addStretch(1)
        self._show_details(False)
        self.set_running(False)

    @staticmethod
    def _format_last_execution(value: str | None) -> str:
        if not value:
            return "N/A"
        date = QDateTime.fromString(value, Qt.DateFormat.ISODate)
        return QLocale().toString(date, QLocale.FormatType.LongFormat) if date.isValid() else value

    def _show_details(self, expanded: bool):
        self.details.setVisible(expanded)
        self.expand_button.setExpand(expanded)
        hint = tr("Hide script details") if expanded else tr("Show script details")
        self.expand_button.setToolTip(hint)
        self.expand_button.setAccessibleName(f"{hint} · {self.script.name}")

    def _details(
        self, commands: Mapping[str, str], snapshots: Mapping[str, Snapshot]
    ) -> list[tuple[str, str]]:
        script = self.script
        action = script.action
        snapshot = snapshots.get(script.snapshot_id)
        details = []
        if isinstance(action, ReplaceText):
            if action.location == ReplaceLocation.TRIGGER:
                details.append((tr("Where to apply changes"), tr("Snapshot from the trigger")))
            elif action.location == ReplaceLocation.SNAPSHOT:
                target = snapshots.get(action.snapshot_id)
                details.append((tr("Snapshot"), target.name if target else action.snapshot_id))
            if action.location != ReplaceLocation.LOCAL:
                target = snapshots.get(action.snapshot_id or script.snapshot_id)
                folder = (
                    next(
                        (
                            item.original_path
                            for item in target.directories
                            if item.folder_id == action.folder_id
                        ),
                        None,
                    )
                    if target and action.folder_id
                    else None
                )
                details.append(
                    (
                        tr("Associated folders"),
                        str(folder) if folder else action.folder_id or tr("All associated folders"),
                    )
                )
            details.append((tr("File"), action.path))
        elif isinstance(action, CreateBackup):
            target = snapshots.get(action.snapshot_id)
            name = target.name if target else action.snapshot_id or tr("Snapshot from the trigger")
            source = tr("Local folders") if action.local else tr("Stored snapshot")
            details.extend(((tr("Snapshot"), name), (tr("Backup source"), source)))
        else:
            # Show command names, without exposing the shell text or variable values.
            names = [commands.get(key, key) for key in action.command_ids]
            sequence = " → ".join(names)
            details.extend(
                (
                    (tr("Command sequence"), sequence),
                    (
                        tr("Working directory"),
                        action.working_directory or tr("Snappy Scripts folder"),
                    ),
                )
            )
        if script.trigger and (script.snapshot_ids or script.snapshot_tags):
            names = [
                snapshots[key].name if key in snapshots else key for key in script.snapshot_ids
            ]
            details.append((tr("Snapshot filter"), ", ".join(names or list(script.snapshot_tags))))
        elif script.trigger and script.snapshot_id:
            details.append(
                (tr("Snapshot filter"), snapshot.name if snapshot else script.snapshot_id)
            )
        if script.catalogue_path:
            details.append((tr("Catalogue"), script.catalogue_path))
        return details

    def _show_options(self):
        self.options_menu.exec(
            self.options_button.mapToGlobal(QPoint(0, self.options_button.height()))
        )

    def _button(self, icon: FluentIcon, title: str, signal) -> TransparentToolButton:
        button = TransparentToolButton(icon, self)
        button.setFixedSize(28, 28)
        button.setAccessibleName(f"{title} · {self.script.name}")
        button.setToolTip(title)
        button.clicked.connect(lambda: signal.emit(self.script.id))
        return button

    @staticmethod
    def _stop_icon() -> QIcon:
        pixmap = QPixmap(32, 32)
        pixmap.setDevicePixelRatio(2)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(AppColor.STOP.color())
        painter.drawRect(QRectF(3, 3, 10, 10))
        painter.end()
        return QIcon(pixmap)

    def sync_switch(self):
        if self.enable_switch is not None:
            with QSignalBlocker(self.enable_switch):
                self.enable_switch.setChecked(self.script.enabled)

    def set_running(
        self,
        running: bool,
        *,
        active: bool = False,
        stoppable: bool = False,
        stopping: bool = False,
    ):
        script = self.script
        self.monitor_button.setVisible(active)
        self.stop_button.setVisible(active and stoppable)
        self.stop_button.setEnabled(not stopping)
        self.stop_button.setToolTip(tr("Stopping script…") if stopping else tr("Stop script"))
        self.run_button.setVisible(script.trigger is None and not (active and stoppable))
        self.edit_action.setEnabled(not active)
        self.remove_action.setEnabled(not active)
        if active != self._running_here:
            self._running_here = active
            if active:
                self.expand_button.setChecked(False)
                self._border_clock.start()
                self._border_timer.start()
            else:
                self._border_timer.stop()
            self.update()
        self.run_button.setEnabled(script.trigger is None and not running)
        if script.trigger is not None:
            hint = tr("This script runs on its trigger.")
        elif running:
            hint = tr("A script is already running.")
        else:
            hint = tr("Run script")
        self.run_button.setToolTip(hint)

    def _update_border(self):
        bounds = self.rect()
        self.update(QRegion(bounds).subtracted(QRegion(bounds.adjusted(10, 10, -10, -10))))

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self._running_here:
            return

        bounds = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if bounds != self._border_bounds:
            path = QPainterPath()
            path.addRoundedRect(bounds, 7, 7)
            self._border_bounds = bounds
            self._border_path = path.toReversed()
            self._border_length = self._border_path.length()
        length = self._border_length
        if length <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = 2.5
        pen = QPen(themeColor(), width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setDashPattern([length * 0.22 / width, length * 0.78 / width])
        pen.setDashOffset(-length * (self._border_clock.elapsed() % 2200) / (2200 * width))
        painter.setPen(pen)
        painter.drawPath(self._border_path)

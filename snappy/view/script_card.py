"""Fluent card for one saved script and its current execution state."""

from collections.abc import Mapping, Sequence

from PySide6.QtCore import (
    QElapsedTimer,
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
    IconWidget,
    InfoBadge,
    RoundMenu,
    SimpleCardWidget,
    StrongBodyLabel,
    SwitchButton,
    TransparentToolButton,
    qconfig,
    themeColor,
)
from qfluentwidgets.components.settings.expand_setting_card import ExpandButton

from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.domain import script_definitions as d
from snappy.view.common.formatting import format_long_datetime

_ICON_BACKGROUNDS = {
    AppColor.SCRIPT_PURPLE: AppColor.SCRIPT_PURPLE_TILE,
    AppColor.SCRIPT_BLUE: AppColor.SCRIPT_BLUE_TILE,
    AppColor.SCRIPT_AMBER: AppColor.SCRIPT_AMBER_TILE,
    AppColor.SCRIPT_TEAL: AppColor.SCRIPT_TEAL_TILE,
    AppColor.SCRIPT_RED: AppColor.SCRIPT_RED_TILE,
    AppColor.SCRIPT_INDIGO: AppColor.SCRIPT_INDIGO_TILE,
    AppColor.SCRIPT_GREEN: AppColor.SCRIPT_GREEN_TILE,
    AppColor.SCRIPT_CYAN: AppColor.SCRIPT_CYAN_TILE,
    AppColor.SCRIPT_ROSE: AppColor.SCRIPT_ROSE_TILE,
    AppColor.SCRIPT_NEUTRAL: AppColor.SCRIPT_NEUTRAL_TILE,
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

_TRIGGER_LABELS = {
    d.EventType.SNAPSHOT_INSTALLED: "Snapshot installed",
    d.EventType.SNAPSHOT_CREATED: "Snapshot created",
    d.EventType.SNAPSHOT_EDITED: "Snapshot modified",
    d.EventType.SNAPSHOT_DELETED: "Snapshot deleted",
    d.EventType.SNAPSHOT_DUPLICATED: "Snapshot duplicated",
    d.EventType.LOCAL_FOLDERS_UPDATED: "Local folders updated",
    d.EventType.BACKUP_CREATED: "Manual backup created",
    d.EventType.BACKUP_DELETED: "Manual backup deleted",
}


class ScriptIconTile(QWidget):
    """Render the original rounded Fluent icon tile using v2 node types."""

    def __init__(self, icon: FluentIcon, color: AppColor, parent: QWidget):
        super().__init__(parent)
        self.icon = icon
        self.color = color
        self.setObjectName("scriptIconTile")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedSize(40, 40)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.glyph = IconWidget(icon, self)
        self.glyph.setFixedSize(18, 18)
        layout.addWidget(self.glyph, alignment=Qt.AlignmentFlag.AlignCenter)
        qconfig.themeChanged.connect(self._apply_theme)
        self._apply_theme()

    def _apply_theme(self) -> None:
        self.glyph.setIcon(self.icon.icon(color=self.color.color()))
        background = _ICON_BACKGROUNDS[self.color]
        self.setStyleSheet(
            "QWidget#scriptIconTile { border-radius: 10px; "
            f"background-color: {background.css()}; }}"
        )


class ScriptCard(SimpleCardWidget):
    """Show a script's start modes, actions, and controls on one Fluent card."""

    play_requested = Signal(str)
    stop_requested = Signal(str)
    enabled_requested = Signal(str, bool)
    edit_requested = Signal(str)
    export_requested = Signal(str)
    remove_requested = Signal(str)
    detail_requested = Signal(str)

    def __init__(self, script: d.Script, commands: Mapping[str, str], parent: QWidget):
        super().__init__(parent)
        self.script = script
        self.commands = commands
        self._active_runs: tuple[object, ...] = ()
        self._active_phases: Mapping[str, str] = {}
        self._latest_run: object | None = None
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
        layout.addSpacing(10)
        row = QHBoxLayout()
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(9)
        icon, color = self._script_appearance()
        row.addWidget(ScriptIconTile(icon, color, self))

        identity = QVBoxLayout()
        identity.setContentsMargins(0, 0, 0, 0)
        identity.setSpacing(1)
        self.title = StrongBodyLabel(script.name, self)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        identity.addWidget(self.title)
        subtitle = script.description.strip() or self._subtitle()
        self.subtitle = CaptionLabel(subtitle, self)
        self.subtitle.setTextFormat(Qt.TextFormat.PlainText)
        self.subtitle.setWordWrap(True)
        identity.addWidget(self.subtitle)
        row.addLayout(identity, 1)

        self.manual_badge: InfoBadge | None = None
        self.automatic_badge: InfoBadge | None = None
        self.enable_switch: SwitchButton | None = None
        if self._has_manual_start():
            self.manual_badge = InfoBadge.info(tr("Manual"), parent=self)
            self.manual_badge.setContentsMargins(7, 2, 7, 2)
            row.addWidget(self.manual_badge)
        if self._has_automatic_start():
            badge_factory = InfoBadge.success if script.automatic_enabled else InfoBadge.info
            self.automatic_badge = badge_factory(tr("Automatic"), parent=self)
            self.automatic_badge.setContentsMargins(7, 2, 7, 2)
            row.addWidget(self.automatic_badge)
            self.enable_switch = SwitchButton(self)
            self.enable_switch.label.hide()
            label = tr("Enable automatic starts")
            self.enable_switch.setToolTip(label)
            self.enable_switch.indicator.setAccessibleName(f"{label} · {script.name}")
            self.enable_switch.setChecked(script.automatic_enabled)
            self.enable_switch.checkedChanged.connect(
                lambda checked: self.enabled_requested.emit(script.id, checked)
            )
            row.addWidget(self.enable_switch)

        self.active_badge = InfoBadge.info("", parent=self)
        self.active_badge.setContentsMargins(7, 2, 7, 2)
        self.active_badge.hide()
        row.addWidget(self.active_badge)

        self.stop_button = self._button(FluentIcon.CANCEL, tr("Stop script"))
        self.stop_button.setIcon(self._stop_icon())
        self.stop_button.clicked.connect(self._stop_active)
        self.stop_button.hide()
        row.addWidget(self.stop_button)
        self.play_button = self._button(FluentIcon.PLAY, tr("Run script"))
        self.play_button.setVisible(self._has_manual_start())
        self.play_button.pressed.connect(lambda: self.expand_button.setChecked(False))
        self.play_button.clicked.connect(lambda: self.play_requested.emit(script.id))
        row.addWidget(self.play_button)

        self.options_button = TransparentToolButton(FluentIcon.MORE, self)
        self.options_button.setFixedSize(28, 28)
        self.options_button.setAccessibleName(tr("Script options"))
        self.options_button.setToolTip(tr("Script options"))
        self.options_menu = RoundMenu(parent=self)
        self.edit_action = Action(FluentIcon.EDIT, tr("Edit script"), self)
        self.remove_action = Action(FluentIcon.DELETE, tr("Remove script"), self)
        self.detail_action = Action(FluentIcon.HISTORY, tr("View latest execution"), self)
        self.export_action = Action(FluentIcon.SHARE, tr("Export script"), self)
        self.edit_action.triggered.connect(lambda: self.edit_requested.emit(script.id))
        self.remove_action.triggered.connect(lambda: self.remove_requested.emit(script.id))
        self.detail_action.triggered.connect(self._show_latest)
        self.export_action.triggered.connect(lambda: self.export_requested.emit(script.id))
        self.options_menu.addActions([self.edit_action, self.remove_action])
        self.options_menu.addSeparator()
        self.options_menu.addActions([self.detail_action, self.export_action])
        self.options_button.clicked.connect(self._show_options)
        row.addWidget(self.options_button)

        self.expand_button = ExpandButton(self)
        self.expand_button.clicked.disconnect()
        self.expand_button.setCheckable(True)
        self.expand_button.toggled.connect(self._show_details)
        row.addWidget(self.expand_button)
        layout.addLayout(row)

        self.details = QWidget(self)
        details_layout = QVBoxLayout(self.details)
        details_layout.setContentsMargins(0, 8, 0, 1)
        details_layout.setSpacing(9)
        details_layout.addWidget(HorizontalSeparator(self.details))
        self.detail_grid = QGridLayout()
        self.detail_grid.setContentsMargins(20, 0, 20, 2)
        self.detail_grid.setHorizontalSpacing(18)
        self.detail_grid.setVerticalSpacing(7)
        self.detail_grid.setColumnStretch(1, 1)
        self._last_execution_value: BodyLabel | None = None
        self._add_details(self._definition_details())
        self._last_execution_value = self._add_detail_row(tr("Last execution"), tr("N/A"))
        details_layout.addLayout(self.detail_grid)
        layout.addWidget(self.details)
        layout.addSpacing(10)
        self._show_details(False)
        self.set_execution_state((), ())

    def _script_appearance(self) -> tuple[FluentIcon, AppColor]:
        automatic = next(
            (node for node in self.script.nodes if isinstance(node, d.AutomaticTrigger)), None
        )
        color = (
            _TRIGGER_COLORS.get(automatic.event, AppColor.SCRIPT_NEUTRAL)
            if automatic is not None
            else AppColor.SCRIPT_NEUTRAL
        )
        actions = tuple(node for node in self.script.nodes if isinstance(node, d.Action))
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

    def _has_manual_start(self) -> bool:
        return any(isinstance(node, d.ManualTrigger) for node in self.script.nodes)

    def _has_automatic_start(self) -> bool:
        return any(isinstance(node, d.AutomaticTrigger) for node in self.script.nodes)

    def _subtitle(self) -> str:
        automatic = next(
            (node for node in self.script.nodes if isinstance(node, d.AutomaticTrigger)), None
        )
        if automatic is not None:
            return tr(_TRIGGER_LABELS[automatic.event])
        action = next((node for node in self.script.nodes if isinstance(node, d.Action)), None)
        if isinstance(action, d.CreateBackup):
            return tr("Create snapshot backup")
        if isinstance(action, d.ReplaceText):
            return tr("Replace text in a file")
        if isinstance(action, d.ReplaceRegex):
            return tr("Replace text with regex")
        if isinstance(action, d.SetIni):
            return tr("Set INI value")
        if isinstance(action, d.SetJson):
            return tr("Set JSON value")
        if isinstance(action, d.RunCommand):
            return tr("Custom CLI script")
        return tr("Script")

    def _definition_details(self) -> list[tuple[str, str]]:
        fields: list[tuple[str, str]] = []
        if self.script.description.strip():
            fields.append((tr("Description"), self.script.description.strip()))
        if self.script.notes.strip():
            fields.append((tr("Notes"), self.script.notes.strip()))
        for node in self.script.nodes:
            if isinstance(node, d.ManualTrigger):
                kind = tr("Manual")
            elif isinstance(node, d.AutomaticTrigger):
                kind = tr("Automatic")
            elif isinstance(node, d.RunCommand):
                kind = tr("Run command")
            elif isinstance(node, d.CreateBackup):
                kind = tr("Backup")
            elif isinstance(node, d.ReplaceText):
                kind = tr("Replace text")
            elif isinstance(node, d.ReplaceRegex):
                kind = tr("Replace text with regex")
            elif isinstance(node, d.SetIni):
                kind = tr("Set INI value")
            elif isinstance(node, d.SetJson):
                kind = tr("Set JSON value")
            else:
                kind = tr("Action")
            name = node.name.strip() or kind
            summary = f"{name} · {kind}" if name != kind else kind
            if isinstance(node, d.RunCommand):
                command_name = self.commands.get(node.command_id, node.command_id)
                summary += f" — {command_name}"
            if node.description.strip():
                summary += f" — {node.description.strip()}"
            fields.append((kind, summary))
        if self.script.working_directory:
            fields.append((tr("Working directory"), self.script.working_directory))
        return fields

    def _add_details(self, fields: Sequence[tuple[str, str]]) -> None:
        for label, value in fields:
            self._add_detail_row(label, value)

    def _add_detail_row(self, label: str, text: str) -> BodyLabel:
        row = self.detail_grid.rowCount()
        heading = StrongBodyLabel(label, self.details)
        heading.setTextColor(*AppColor.MUTED_LABEL.pair())
        value = BodyLabel(text, self.details)
        value.setTextFormat(Qt.TextFormat.PlainText)
        value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        value.setWordWrap(True)
        self.detail_grid.addWidget(heading, row, 0, Qt.AlignmentFlag.AlignTop)
        self.detail_grid.addWidget(value, row, 1)
        return value

    def _button(self, icon: FluentIcon, title: str) -> TransparentToolButton:
        button = TransparentToolButton(icon, self)
        button.setFixedSize(28, 28)
        button.setAccessibleName(f"{title} · {self.script.name}")
        button.setToolTip(title)
        return button

    def _show_options(self) -> None:
        self.options_menu.exec(
            self.options_button.mapToGlobal(QPoint(0, self.options_button.height()))
        )

    def _show_details(self, expanded: bool) -> None:
        self.details.setVisible(expanded)
        self.expand_button.setExpand(expanded)
        hint = tr("Hide script details") if expanded else tr("Show script details")
        self.expand_button.setToolTip(hint)
        self.expand_button.setAccessibleName(f"{hint} · {self.script.name}")

    def _show_latest(self) -> None:
        run_id = getattr(self._latest_run, "id", None)
        if run_id:
            self.detail_requested.emit(run_id)

    def sync_automatic_switch(self, enabled: bool) -> None:
        if self.enable_switch is not None:
            with QSignalBlocker(self.enable_switch):
                self.enable_switch.setChecked(enabled)

    def set_automatic_enabled(self, enabled: bool) -> None:
        if self.enable_switch is not None:
            self.enable_switch.setEnabled(enabled)

    def set_execution_state(
        self,
        runs: Sequence[object],
        active_runs: Sequence[object],
        active_phases: Mapping[str, str] | None = None,
    ) -> None:
        self._active_runs = tuple(active_runs)
        phases = active_phases or {}
        self._active_phases = phases
        self.active_badge.setText(f"{len(self._active_runs)} {tr('running')}")
        self.active_badge.setVisible(bool(self._active_runs))
        active = bool(self._active_runs)
        self.stop_button.setVisible(active)
        self.stop_button.setEnabled(
            any(phases.get(getattr(run, "id", "")) != "stopping" for run in self._active_runs)
        )
        self.stop_button.setToolTip(
            tr("Stopping script…")
            if self._active_runs
            and all(phases.get(getattr(run, "id", "")) == "stopping" for run in self._active_runs)
            else tr("Stop script")
        )
        self.edit_action.setEnabled(not active)
        self.remove_action.setEnabled(not active)
        self.play_button.setVisible(self._has_manual_start() and not active)
        self.play_button.setEnabled(not active)
        self.play_button.setToolTip(
            tr("A script is already running.") if active else tr("Run script")
        )
        if active != self._running_here:
            self._running_here = active
            if active:
                self.expand_button.setChecked(False)
                self._border_clock.start()
                self._border_timer.start()
            else:
                self._border_timer.stop()
            self.update()
        completed = [
            run
            for run in runs
            if getattr(run, "started_at", "") and getattr(run, "started_at", "") != tr("Preparing")
        ]
        self._latest_run = max(
            completed, key=lambda run: str(getattr(run, "started_at", "")), default=None
        )
        self.detail_action.setEnabled(self._latest_run is not None)
        if self._last_execution_value is not None:
            if self._latest_run is None:
                self._last_execution_value.setText(tr("N/A"))
            else:
                started_at = str(getattr(self._latest_run, "started_at", ""))
                status = str(getattr(self._latest_run, "status", ""))
                try:
                    date = format_long_datetime(started_at)
                except (TypeError, ValueError):
                    date = started_at
                self._last_execution_value.setText(
                    " · ".join(part for part in (date, status) if part)
                )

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

    def _update_border(self) -> None:
        bounds = self.rect()
        self.update(QRegion(bounds).subtracted(QRegion(bounds.adjusted(10, 10, -10, -10))))

    def paintEvent(self, e) -> None:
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
        if self._border_length <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = 2.5
        pen = QPen(themeColor(), width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setDashPattern([self._border_length * 0.22 / width, self._border_length * 0.78 / width])
        pen.setDashOffset(
            -self._border_length * (self._border_clock.elapsed() % 2200) / (2200 * width)
        )
        painter.setPen(pen)
        painter.drawPath(self._border_path)

    def _stop_active(self) -> None:
        stoppable = tuple(
            run
            for run in self._active_runs
            if self._active_phases.get(getattr(run, "id", "")) != "stopping"
        )
        if len(stoppable) == 1:
            run_id = getattr(stoppable[0], "id", None)
            if run_id:
                self.stop_requested.emit(run_id)
            return
        if not stoppable:
            return
        menu = RoundMenu(parent=self)
        for run in stoppable:
            run_id = getattr(run, "id", None)
            label = " · ".join(
                str(value)
                for value in (
                    getattr(run, "trigger_name", ""),
                    getattr(run, "started_at", ""),
                    self._active_phases.get(getattr(run, "id", ""), getattr(run, "status", "")),
                )
                if value
            ) or str(run_id)
            action = Action(label, self)
            action.triggered.connect(
                lambda checked=False, identity=run_id: self.stop_requested.emit(identity)
            )
            menu.addAction(action)
        menu.exec(self.stop_button.mapToGlobal(QPoint(0, self.stop_button.height())))

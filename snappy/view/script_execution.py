"""Fluent execution dashboard and live command console."""

from collections.abc import Callable, Sequence
from datetime import datetime
from functools import partial
from pathlib import Path

from loguru import logger
from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import QDateTime, QLocale, QRect, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QPainter, QPalette, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPlainTextEdit,
    QScrollArea,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    ComboBox,
    DropDownPushButton,
    FluentIcon,
    InfoBadge,
    InfoBarIcon,
    PushButton,
    RoundMenu,
    StrongBodyLabel,
    SubtitleLabel,
    TitleLabel,
    TransparentToolButton,
    qconfig,
)

from snappy.application.app import AppSettings
from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.domain.scripts import RunRecord
from snappy.model.script_management.actions import _ShellOutputDecoder
from snappy.model.script_management.run_logs import STREAMS, export_logs, log_paths
from snappy.view.common.metrics import MetricsPanel
from snappy.view.common.script_font import script_text_font
from snappy.view.common.table import SnappyTableWidget
from snappy.view.util.scripts_appearance import ScriptAppearanceResolver, ScriptIconTile
from snappy.view.util.scripts_notifications import ScriptNotifications as notifications
from snappy.view.util.scripts_presentation import ScriptPresentation


class _Surface(QFrame):
    """A passive panel. Its appearance is independent of pointer state."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("executionSurface")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)

    @staticmethod
    def _label(widget, text, parent):
        label = widget(text, parent)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    @staticmethod
    def _fill(widget: QWidget, color: str) -> None:
        palette = widget.palette()
        widget.setBackgroundRole(QPalette.ColorRole.Window)
        palette.setColor(QPalette.ColorRole.Window, QColor(color))
        widget.setPalette(palette)
        widget.setAutoFillBackground(True)


class _LineNumbers(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def paintEvent(self, event):
        editor = self.editor
        painter = QPainter(self)
        painter.setFont(editor.font())
        painter.setPen(editor.palette().color(QPalette.ColorRole.PlaceholderText))
        block = editor.firstVisibleBlock()
        while block.isValid():
            bounds = editor.blockBoundingGeometry(block).translated(editor.contentOffset())
            top = int(bounds.top())
            if top > event.rect().bottom():
                break
            if block.isVisible():
                painter.drawText(
                    QRect(0, top, self.width() - 6, editor.fontMetrics().height()),
                    Qt.AlignmentFlag.AlignRight,
                    str(block.blockNumber() + 1),
                )
            block = block.next()


class _Console(QPlainTextEdit):
    def __init__(self, parent):
        super().__init__(parent)
        self.numbers = _LineNumbers(self)
        self.blockCountChanged.connect(self._layout_numbers)
        self.updateRequest.connect(lambda *_: self.numbers.update())
        AppSettings.script_font_size.valueChanged.connect(self._update_font)
        self._update_font()

    def _update_font(self):
        self.setFont(script_text_font())
        self._layout_numbers()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "numbers"):
            self._layout_numbers()

    def _layout_numbers(self):
        digits = max(2, len(str(self.blockCount())))
        width = 12 + digits * self.fontMetrics().horizontalAdvance("9")
        self.setViewportMargins(width, 0, 0, 0)
        viewport = self.viewport().geometry()
        self.numbers.setGeometry(viewport.x() - width, viewport.y(), width, viewport.height())
        self.numbers.update()


class _CommandSequence(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.sequence = QVBoxLayout(self)
        self.sequence.setContentsMargins(0, 0, 0, 0)
        self.hide()

    def show_commands(self, command_runs):
        while (item := self.sequence.takeAt(0)) is not None:
            if (widget := item.widget()) is not None:
                widget.hide()
                widget.deleteLater()
        self.setVisible(bool(command_runs))
        if not command_runs:
            return
        heading_widget = QWidget(self)
        heading = QHBoxLayout(heading_widget)
        heading.setContentsMargins(0, 0, 0, 0)
        heading.addWidget(SubtitleLabel(tr("Command sequence"), self))
        heading.addStretch()
        completed = sum(state == "completed" for _, _, state, _ in command_runs)
        heading.addWidget(
            CaptionLabel(
                tr(
                    "{done} of {total} completed",
                    done=completed,
                    total=len(command_runs),
                ),
                self,
            )
        )
        self.sequence.addWidget(heading_widget)
        states = {
            "completed": (InfoBadge.success, "Completed", "Process finished successfully"),
            "failed": (InfoBadge.error, "Failed", "Process finished with an error"),
            "running": (InfoBadge.info, "Running", "Process is still active"),
            "timeout": (InfoBadge.warning, "Timeout", "Maximum execution time exceeded"),
            "cancelled": (InfoBadge.attension, "Cancelled", "Execution interrupted"),
            "pending": (InfoBadge.attension, "Pending", "Waiting to run"),
        }
        for name, executable, state, _ in command_runs:
            card = _Surface(self)
            row = QHBoxLayout(card)
            text = QVBoxLayout()
            text.addWidget(_Surface._label(StrongBodyLabel, name, card))
            if executable:
                text.addWidget(_Surface._label(CaptionLabel, executable, card))
            row.addLayout(text, 1)
            badge, label, description = states[state]
            text.addWidget(_Surface._label(CaptionLabel, tr(description), card))
            if state in {"cancelled", "pending"}:
                row.addWidget(
                    InfoBadge.custom(tr(label), *AppColor.INACTIVE_BADGE.pair(), parent=card)
                )
            else:
                row.addWidget(badge(tr(label), parent=card))
            self.sequence.addWidget(card)
        self.show()


class _AdditionalDetails(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(SubtitleLabel(tr("Additional details"), self))
        details = _Surface(self)
        self.fields = QGridLayout(details)
        self.fields.setContentsMargins(14, 12, 14, 12)
        self.fields.setHorizontalSpacing(18)
        self.fields.setColumnStretch(1, 1)
        layout.addWidget(details)
        self.hide()

    def show_run_details(self, run: RunRecord):
        while (item := self.fields.takeAt(0)) is not None:
            if (widget := item.widget()) is not None:
                widget.hide()
                widget.deleteLater()
        try:
            timezone = run.timezone or datetime.fromisoformat(run.date).tzname()
        except ValueError:
            timezone = run.timezone
        rows = [
            (tr("Action"), tr(run.action) if run.action else ""),
            (tr("Catalogue"), run.catalogue),
            (tr("Snapshot"), run.snapshot),
            (tr("Working directory"), run.working_directory),
            (
                tr("Shell"),
                "\n".join(run.shells)
                or "\n".join(command.partition(" · ")[2] for command in run.commands).strip(),
            ),
            (tr("Time zone"), timezone),
            (tr("Target"), run.target),
            (tr("Recovery copies"), "\n".join(run.recovery_paths)),
            (tr("Error"), run.reason),
            (tr("Output"), tr("Output was truncated.") if run.output_truncated else ""),
        ]
        for row, (name, value) in enumerate((name, value) for name, value in rows if value):
            label = StrongBodyLabel(name, self)
            text = _Surface._label(BodyLabel, value, self)
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.fields.addWidget(label, row, 0, Qt.AlignmentFlag.AlignTop)
            self.fields.addWidget(text, row, 1)
        self.show()


class ScriptRunDetails(QDialog):
    stop_requested = Signal()
    export_finished = Signal(str)
    preview_read = Signal(int, int, str)

    def __init__(
        self,
        name: str,
        parent: QWidget,
        *,
        live: bool = False,
        stoppable: bool = False,
        logs_root: Path | None = None,
        action=None,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setObjectName("executionDialog")
        self.setWindowTitle(tr("Script execution details"))
        self.setMinimumSize(520, 400)
        self.resize(820, 780)
        self.logs_root = logs_root
        self.logs: dict[str, Path] = {}
        self.output_size = 0
        self.command_runs = ()
        self._follow_running_command = live
        self.log_id = ""
        self.separate_commands = False
        self.legacy_output = ""
        self._preview_key = None
        self._preview_generation = 0
        self._preview_offset = 0
        self._preview_pending = False
        self._preview_decoder = _ShellOutputDecoder()
        self.preview_timer = QTimer(self)
        self.preview_timer.setInterval(300)
        self.preview_timer.timeout.connect(self._refresh_console)
        self.preview_read.connect(self._append_preview)
        if live and logs_root is not None:
            self.preview_timer.start()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 12)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(self.scroll_area, 1)
        self.page = page = QWidget()
        self.page.setObjectName("executionPage")
        self.scroll_area.viewport().setObjectName("executionViewport")
        self.scroll_area.setWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 18, 22, 12)
        layout.setSpacing(18)

        header = QHBoxLayout()
        self._icon_action = action
        self.icon_tile = ScriptIconTile(ScriptAppearanceResolver.resolve(action), 48, 22, page)
        header.addWidget(self.icon_tile)
        title = QVBoxLayout()
        title.setSpacing(2)
        title.addWidget(_Surface._label(TitleLabel, name, page))
        self.date = CaptionLabel("", page)
        title.addWidget(self.date)
        header.addLayout(title, 1)
        self.status = InfoBadge.info(tr("Script running") if live else "", parent=page)
        header.addWidget(self.status)
        self.header = header
        layout.addLayout(header)

        metrics = MetricsPanel(
            [(tr("Duration"), "—"), (tr("Exit code"), "—"), (tr("Run"), "—")],
            page,
        )
        self.metrics = metrics.value_labels
        layout.addWidget(metrics)

        self.commands = _CommandSequence(page)
        layout.addWidget(self.commands)

        layout.addSpacing(8)
        output_header = QHBoxLayout()
        output_header.addWidget(SubtitleLabel(tr("Output"), page))
        output_header.addStretch()
        self.line_count = CaptionLabel("", page)
        output_header.addWidget(self.line_count)
        layout.addLayout(output_header)
        panel = _Surface(page)
        console_layout = QVBoxLayout(panel)
        console_layout.setContentsMargins(12, 8, 12, 8)
        toolbar = QHBoxLayout()
        toolbar.addWidget(StrongBodyLabel(tr("Console"), panel))
        toolbar.addStretch()
        self.command_selector = ComboBox(panel)
        self.command_selector.setAccessibleName(tr("Command"))
        self.command_selector.setMaximumWidth(185)
        self.command_selector.hide()
        toolbar.addWidget(self.command_selector)
        self.stream_selector = ComboBox(panel)
        self.stream_selector.setAccessibleName(tr("Console stream"))
        for name in ("stdout", "stderr", "stdin"):
            self.stream_selector.addItem(name, userData=name)
        toolbar.addWidget(self.stream_selector)
        wrap = TransparentToolButton(FluentIcon.ALIGNMENT, panel)
        wrap.setCheckable(True)
        wrap.setToolTip(tr("Wrap output lines"))
        wrap.toggled.connect(self._set_wrap)
        toolbar.addWidget(wrap)
        copy = PushButton(FluentIcon.COPY, tr("Copy"), panel)
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.console.toPlainText()))
        toolbar.addWidget(copy)
        console_layout.addLayout(toolbar)
        self.console = _Console(panel)
        self.console.setReadOnly(True)
        self.console.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.console.setMinimumHeight(190)
        self.console.setPlaceholderText(tr("No command output available."))
        self.console.textChanged.connect(self._update_line_count)
        console_layout.addWidget(self.console, 1)
        footer = QHBoxLayout()
        self.process_status = CaptionLabel("", panel)
        footer.addWidget(self.process_status, 1)
        footer.addWidget(CaptionLabel(tr("Text preview"), panel))
        console_layout.addLayout(footer)
        layout.addWidget(panel, 1)

        self.additional = _AdditionalDetails(page)
        layout.addWidget(self.additional)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(22, 0, 22, 0)
        self.stop_button = PushButton(FluentIcon.CANCEL, tr("Stop script"), self)
        self.stop_button.setObjectName("stopScriptButton")
        self.stop_button.setVisible(live and stoppable)
        self.stop_button.clicked.connect(self.stop_requested.emit)
        buttons.addWidget(self.stop_button)
        buttons.addStretch()
        self.export = DropDownPushButton(tr("Export logs"), self, FluentIcon.DOWNLOAD)
        menu = RoundMenu(parent=self.export)
        for stream in (*STREAMS, None):
            action = Action(tr("All streams") if stream is None else stream, menu)
            action.triggered.connect(partial(self._export, stream))
            menu.addAction(action)
        self.export.setMenu(menu)
        self.export.setEnabled(False)
        buttons.addWidget(self.export)
        close = PushButton(tr("Close"), self)
        close.clicked.connect(self.close)
        buttons.addWidget(close)
        root.addLayout(buttons)
        self.export_finished.connect(self._report_export)
        self.command_selector.currentIndexChanged.connect(self._refresh_console)
        self.command_selector.activated.connect(self._stop_following_command)
        self.stream_selector.currentIndexChanged.connect(self._refresh_console)
        self._update_line_count()
        qconfig.themeChanged.connect(self._apply_theme)
        self._apply_theme()

    def _apply_theme(self):
        page = AppColor.EXECUTION_BACKGROUND.css()
        surface = AppColor.CARD_SURFACE.css()
        border = AppColor.CARD_BORDER.css()
        console = AppColor.CONSOLE_BACKGROUND.css()
        text = AppColor.CONSOLE_TEXT.css()
        muted = AppColor.CONSOLE_MUTED.css()
        for widget in (self, self.scroll_area.viewport(), self.page):
            _Surface._fill(widget, page)
            widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            "#executionDialog, #executionPage, #executionViewport {"
            f"background-color: {page};"
            "}"
            "QPushButton#stopScriptButton:enabled {"
            f"color: {AppColor.ERROR.css()}; border-color: {AppColor.ERROR.css()};"
            "}"
            "QFrame#executionSurface {"
            f"background-color: {surface}; border: 1px solid {border}; border-radius: 12px;"
            "}"
        )
        self.scroll_area.verticalScrollBar().setStyleSheet(
            f"QScrollBar:vertical {{ background: {page}; width: 10px; margin: 3px 1px; }}"
            f"QScrollBar::handle:vertical {{ background: {muted}; border-radius: 3px; "
            "min-height: 28px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }"
        )
        self.console.setStyleSheet(
            "QPlainTextEdit {"
            f"background-color: {console}; color: {text}; border: 1px solid {border};"
            "border-radius: 6px;"
            "}"
        )
        palette = self.console.palette()
        palette.setColor(QPalette.ColorRole.Base, QColor(console))
        palette.setColor(QPalette.ColorRole.Text, QColor(text))
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(muted))
        self.console.setPalette(palette)
        _Surface._fill(self.console.viewport(), console)
        _Surface._fill(self.console.numbers, console)

    def _set_wrap(self, enabled: bool):
        mode = (
            QPlainTextEdit.LineWrapMode.WidgetWidth
            if enabled
            else QPlainTextEdit.LineWrapMode.NoWrap
        )
        self.console.setLineWrapMode(mode)

    def _update_line_count(self):
        count = 0 if self.console.document().isEmpty() else self.console.document().blockCount()
        self.line_count.setText(tr("{count} lines", count=count))

    def append_output(self, chunk: str):
        remaining = 1_000_000 - self.output_size
        if remaining > 0:
            self.console.moveCursor(QTextCursor.MoveOperation.End)
            self.console.insertPlainText(chunk[:remaining])
            self.console.ensureCursorVisible()
            self.output_size += min(remaining, len(chunk))

    def show_stopping(self):
        self.stop_button.setEnabled(False)
        self.status.setText(tr("Stopping script…"))

    def show_result(self, run: RunRecord):
        self.stop_button.hide()
        date = QDateTime.fromString(run.date, Qt.DateFormat.ISODate)
        self.date.setText(
            QLocale().toString(date, QLocale.FormatType.LongFormat) if date.isValid() else run.date
        )
        if run.cancelled:
            status = InfoBadge.custom(
                tr("Cancelled"),
                *AppColor.INACTIVE_BADGE.pair(),
                parent=self.status.parentWidget(),
            )
        else:
            badge = InfoBadge.success if run.success else InfoBadge.error
            status = badge(
                tr("Script completed") if run.success else tr("Script failed"),
                parent=self.status.parentWidget(),
            )
        self.header.replaceWidget(self.status, status)
        self.status.deleteLater()
        self.status = status
        duration = (
            tr("{ms} ms", ms=round(run.duration * 1000))
            if run.duration < 1
            else tr("{seconds:.2f} s", seconds=run.duration)
        )
        self.metrics[0].setText(duration)
        self.metrics[1].setText(str(run.code) if run.code is not None else "—")
        self.metrics[2].setText(
            tr(ScriptPresentation.TRIGGER_NAMES[run.trigger]) if run.trigger else tr("Manually")
        )
        self.preview_timer.stop()
        self.icon_tile.set_appearance(
            ScriptAppearanceResolver.resolve(self._icon_action or run.action, run.trigger)
        )
        self.legacy_output = run.output
        entries = run.command_runs or tuple(
            (
                *command.partition(" · ")[::2],
                "completed" if run.success or index < len(run.commands) - 1 else "failed",
                "",
            )
            for index, command in enumerate(run.commands)
        )
        self.set_commands(run.log_id, entries, separate=bool(run.command_runs))
        self.process_status.setText(
            tr("Process exited with code {code}", code=run.code)
            if run.code is not None
            else self.status.text()
        )
        self.additional.show_run_details(run)

    def _stop_following_command(self, _index: int):
        self._follow_running_command = False

    def set_commands(self, log_id, entries, *, separate=True):
        self.log_id = log_id
        self.separate_commands = separate
        previous = self.command_selector.currentIndex()
        if len(entries) != self.command_selector.count():
            self.command_selector.blockSignals(True)
            self.command_selector.clear()
            for index, (name, _, _, _) in enumerate(entries):
                self.command_selector.addItem(f"{index + 1}. {name}")
            self.command_selector.setCurrentIndex(max(0, min(previous, len(entries) - 1)))
            self.command_selector.blockSignals(False)
        self.command_selector.setVisible(bool(entries) and separate)
        self.command_runs = entries
        if self._follow_running_command:
            running = next(
                (index for index, entry in enumerate(entries) if entry[2] == "running"), None
            )
            if running is not None:
                self.command_selector.setCurrentIndex(running)
        self.commands.show_commands(self.command_runs)
        self._refresh_console()

    def _refresh_console(self):
        index = self.command_selector.currentIndex()
        entry = self.command_runs[index] if 0 <= index < len(self.command_runs) else None
        stream = self.stream_selector.currentData() or "stdout"
        root = self.logs_root
        self.logs = log_paths(root, self.log_id) if root is not None else {}
        live = self.preview_timer.isActive()
        if not live:
            self.logs = {name: path for name, path in self.logs.items() if path.is_file()}
        self.export.setEnabled(len(self.logs) == len(STREAMS))
        logs = (
            log_paths(root, self.log_id, index)
            if root is not None and entry is not None and self.separate_commands
            else self.logs
        )
        path = logs.get(stream)
        if not live and path is not None and not path.is_file():
            path = None
        self.console.setPlaceholderText(
            tr("Console logs are no longer available for this execution.")
            if not live and self.log_id and path is None
            else tr("No command output available.")
        )
        encoding = entry[3] if entry else ""
        key = (path, stream, encoding, live)
        if key != self._preview_key:
            self._preview_key = key
            self._preview_generation += 1
            self._preview_offset = 0
            self.output_size = 0
            self._preview_decoder = _ShellOutputDecoder(encoding)
            fallback = self.legacy_output if not self.log_id and stream == "stdout" else ""
            self.console.setPlainText(fallback)
        if path is None or self._preview_pending or self._preview_offset >= 1_000_000:
            return

        self._preview_pending = True
        generation = self._preview_generation
        offset = self._preview_offset
        decoder = self._preview_decoder
        chunk_size = min(16 * 1024, 1_000_000 - offset)

        def read():
            try:
                with path.open("rb") as source:
                    source.seek(offset)
                    raw = source.read(chunk_size)
                text = decoder.decode(raw, final=not live and len(raw) < chunk_size)
                size = len(raw)
            except (OSError, UnicodeError, LookupError):
                size, text = 0, ""
            try:
                self.preview_read.emit(generation, size, text)
            except RuntimeError:
                pass  # The monitor may have been closed while the read was pending.

        QThreadPool.globalInstance().start(read)

    @Slot(int, int, str)
    def _append_preview(self, generation: int, size: int, text: str):
        self._preview_pending = False
        if generation != self._preview_generation:
            self._refresh_console()
            return
        self._preview_offset += size
        if text:
            self.append_output(text)
        if not self.preview_timer.isActive() and size == 16 * 1024:
            self._refresh_console()

    def _export(self, stream: str | None, _checked=False):
        suffix = ".zip" if stream is None else ".log"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export logs"),
            f"{stream or 'script-logs'}{suffix}",
            f"*{suffix}",
        )
        if not filename:
            return
        self.export.setEnabled(False)

        def write():
            try:
                export_logs(self.logs, Path(filename), stream)
                message = ""
            except OSError as error:
                logger.error("Script log export failed error_type={}", type(error).__name__)
                message = str(error)
            try:
                self.export_finished.emit(message)
            except RuntimeError:
                pass  # The non-modal window may have been closed during export.

        QThreadPool.globalInstance().start(write)

    def _report_export(self, error: str):
        self.export.setEnabled(True)
        notifications.notify(
            self,
            InfoBarIcon.ERROR if error else InfoBarIcon.SUCCESS,
            tr("Export logs"),
            error or tr("Logs exported."),
        )


class ExecutionHistoryDialog(FormDialog):
    """Script execution history and filtering."""

    def __init__(
        self,
        parent: QWidget,
        title: str,
        headers: list[str],
        rows: Sequence[Sequence[str]],
        *,
        groups: Sequence[tuple[str, str]] = (),
        open_row: Callable[[int, QWidget], None] | None = None,
    ):
        super().__init__(title, parent, translate=tr)
        self.widget.setMinimumWidth(min(850, max(530, parent.width() - 50)))
        self._rows = rows
        self._groups = groups
        self._visible_rows: list[int] = []
        self.table = SnappyTableWidget(self, column_weights=(1,) * len(headers))
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setMinimumHeight(285)
        if groups:
            selection = ComboBox(self)
            selection.setAccessibleName(tr("Filter by script"))
            selection.addItem(tr("All scripts"), userData=None)
            for key, name in dict(reversed(groups)).items():
                selection.addItem(name, userData=key)
            selection.currentIndexChanged.connect(lambda _: self._populate(selection.currentData()))
            self.form().addRow(tr("Filter by script"), selection)
        self._populate()
        if open_row is not None:
            self.table.cellDoubleClicked.connect(
                lambda row, _: open_row(self._visible_rows[row], self)
            )
        self.form().addRow(self.table)
        self.yesButton.hide()
        self.cancelButton.setText(tr("Close"))

    def _populate(self, group: str | None = None):
        self._visible_rows = [
            index
            for index in range(len(self._rows))
            if group is None or self._groups[index][0] == group
        ]
        self.table.setRowCount(len(self._visible_rows))
        for row, source_row in enumerate(self._visible_rows):
            for column, value in enumerate(self._rows[source_row]):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.ToolTipRole, value)
                self.table.setItem(row, column, item)

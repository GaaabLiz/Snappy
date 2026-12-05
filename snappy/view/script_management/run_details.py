"""Fluent execution dashboard and live command console."""

from datetime import datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import QDateTime, QLocale, QRect, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QFontDatabase, QPainter, QPalette, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    DropDownPushButton,
    FluentIcon,
    IconWidget,
    InfoBadge,
    InfoBarIcon,
    PushButton,
    RoundMenu,
    StrongBodyLabel,
    SubtitleLabel,
    TitleLabel,
    TransparentToolButton,
    isDarkTheme,
    qconfig,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import RunRecord
from snappy.model.script_management.run_logs import STREAMS, export_logs, log_paths
from snappy.view.script_management.notifications import notify
from snappy.view.script_management.wizard import TRIGGER_NAMES


def _label(widget, text, parent):
    label = widget(text, parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class _Surface(QFrame):
    """A passive panel. Its appearance is independent of pointer state."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("executionSurface")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)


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


class RunDetails(QDialog):
    export_finished = Signal(str)

    def __init__(
        self, name: str, parent: QWidget, *, live: bool = False, logs_root: Path | None = None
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

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 12)
        self.scroll = QScrollArea(self)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(self.scroll, 1)
        self.page = page = QWidget()
        self.page.setObjectName("executionPage")
        self.scroll.viewport().setObjectName("executionViewport")
        self.scroll.setWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 18, 22, 12)
        layout.setSpacing(18)

        header = QHBoxLayout()
        icon_tile = _Surface(page)
        icon_tile.setFixedSize(48, 48)
        tile = QHBoxLayout(icon_tile)
        icon = IconWidget(FluentIcon.COMMAND_PROMPT, icon_tile)
        icon.setFixedSize(22, 22)
        tile.addWidget(icon)
        header.addWidget(icon_tile)
        title = QVBoxLayout()
        title.addWidget(_label(TitleLabel, name, page))
        self.date = CaptionLabel("", page)
        title.addWidget(self.date)
        header.addLayout(title, 1)
        self.status = InfoBadge.info(tr("Script running") if live else "", parent=page)
        header.addWidget(self.status)
        self.header = header
        layout.addLayout(header)

        metrics = _Surface(page)
        metric_row = QHBoxLayout(metrics)
        metric_row.setContentsMargins(14, 12, 14, 12)
        self.metrics = []
        for label in (tr("Duration"), tr("Exit code"), tr("Run")):
            column = QVBoxLayout()
            column.addWidget(CaptionLabel(label, metrics))
            value = SubtitleLabel("—", metrics)
            column.addWidget(value)
            metric_row.addLayout(column, 1)
            self.metrics.append(value)
        layout.addWidget(metrics)

        self.commands = QWidget(page)
        self.sequence = QVBoxLayout(self.commands)
        self.sequence.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.commands)
        self.commands.hide()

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
        self.console.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.console._layout_numbers()
        self.console.setPlaceholderText(tr("No command output available."))
        self.console.textChanged.connect(self._update_line_count)
        console_layout.addWidget(self.console, 1)
        footer = QHBoxLayout()
        self.process_status = CaptionLabel("", panel)
        footer.addWidget(self.process_status, 1)
        footer.addWidget(CaptionLabel(tr("Text preview"), panel))
        console_layout.addLayout(footer)
        layout.addWidget(panel, 1)

        self.additional = QWidget(page)
        additional = QVBoxLayout(self.additional)
        additional.setContentsMargins(0, 0, 0, 0)
        additional.addWidget(SubtitleLabel(tr("Additional details"), page))
        details = _Surface(page)
        self.fields = QGridLayout(details)
        self.fields.setContentsMargins(14, 12, 14, 12)
        self.fields.setHorizontalSpacing(18)
        self.fields.setColumnStretch(1, 1)
        additional.addWidget(details)
        layout.addWidget(self.additional)
        self.additional.hide()

        buttons = QHBoxLayout()
        buttons.setContentsMargins(22, 0, 22, 0)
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
        self._update_line_count()
        qconfig.themeChanged.connect(self._apply_theme)
        self._apply_theme()

    def _apply_theme(self):
        if isDarkTheme():
            page, surface, border, console, text, muted = (
                "#1c1c1e",
                "#252527",
                "#3b3b40",
                "#141416",
                "#f4f4f5",
                "#a4a4ab",
            )
        else:
            page, surface, border, console, text, muted = (
                "#f7f7f8",
                "#ffffff",
                "#d9d9df",
                "#f2f2f5",
                "#202026",
                "#595963",
            )
        for widget in (self, self.scroll.viewport(), self.page):
            _fill(widget, page)
            widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            "#executionDialog, #executionPage, #executionViewport {"
            f"background-color: {page};"
            "}"
            "QFrame#executionSurface {"
            f"background-color: {surface}; border: 1px solid {border}; border-radius: 12px;"
            "}"
        )
        self.scroll.verticalScrollBar().setStyleSheet(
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
        _fill(self.console.viewport(), console)
        _fill(self.console.numbers, console)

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

    def show_result(self, run: RunRecord):
        date = QDateTime.fromString(run.date, Qt.DateFormat.ISODate)
        self.date.setText(
            QLocale().toString(date, QLocale.FormatType.LongFormat) if date.isValid() else run.date
        )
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
        self.metrics[2].setText(tr(TRIGGER_NAMES[run.trigger]) if run.trigger else tr("Manually"))
        self._show_sequence(run)
        self.console.setPlainText(run.output)
        self.process_status.setText(
            tr("Process exited with code {code}", code=run.code)
            if run.code is not None
            else self.status.text()
        )
        self._show_details(run)
        if self.logs_root is not None:
            self.logs = log_paths(self.logs_root, run.log_id)
        self.export.setEnabled(
            bool(self.logs) and all(path.is_file() for path in self.logs.values())
        )

    def _show_sequence(self, run: RunRecord):
        while self.sequence.count():
            item = self.sequence.takeAt(0)
            if (widget := item.widget()) is not None:
                widget.hide()
                widget.deleteLater()
        self.commands.setVisible(bool(run.commands))
        if not run.commands:
            return
        heading_widget = QWidget(self.commands)
        heading = QHBoxLayout(heading_widget)
        heading.setContentsMargins(0, 0, 0, 0)
        heading.addWidget(SubtitleLabel(tr("Command sequence"), self.commands))
        heading.addStretch()
        completed = len(run.commands) if run.success else len(run.commands) - 1
        heading.addWidget(
            CaptionLabel(
                tr(
                    "{done} of {total} completed",
                    done=completed,
                    total=run.command_count or len(run.commands),
                ),
                self.commands,
            )
        )
        self.sequence.addWidget(heading_widget)
        for index, command in enumerate(run.commands):
            name, _, executable = command.partition(" · ")
            card = _Surface(self.commands)
            row = QHBoxLayout(card)
            text = QVBoxLayout()
            text.addWidget(_label(StrongBodyLabel, name, card))
            if executable:
                text.addWidget(_label(CaptionLabel, executable, card))
            row.addLayout(text, 1)
            passed = index < completed
            badge = InfoBadge.success if passed else InfoBadge.error
            row.addWidget(badge(tr("Succeeded") if passed else tr("Failed"), parent=card))
            self.sequence.addWidget(card)
        self.commands.show()

    def _show_details(self, run: RunRecord):
        while self.fields.count():
            widget = self.fields.takeAt(0).widget()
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
            label = StrongBodyLabel(name, self.additional)
            text = _label(BodyLabel, value, self.additional)
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.fields.addWidget(label, row, 0, Qt.AlignmentFlag.AlignTop)
            self.fields.addWidget(text, row, 1)
        self.additional.show()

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
                message = str(error)
            try:
                self.export_finished.emit(message)
            except RuntimeError:
                pass  # The non-modal window may have been closed during export.

        QThreadPool.globalInstance().start(write)

    def _report_export(self, error: str):
        self.export.setEnabled(True)
        notify(
            self,
            InfoBarIcon.ERROR if error else InfoBarIcon.SUCCESS,
            tr("Export logs"),
            error or tr("Logs exported."),
        )

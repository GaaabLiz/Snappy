"""Non-modal execution details and live command output."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QPalette, QTextCursor
from PySide6.QtWidgets import QDialog, QVBoxLayout, QWidget
from qfluentwidgets import (
    PlainTextEdit,
    PushButton,
    SingleDirectionScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
    isDarkTheme,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import RunRecord
from snappy.view.script_management.editors import paragraph
from snappy.view.script_management.wizard import TRIGGER_NAMES


class RunDetails(QDialog):
    def __init__(self, name: str, parent: QWidget, *, live: bool = False):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(tr("Script execution details"))
        self.setMinimumSize(480, 340)
        self.resize(760, 550)
        palette = self.palette()
        palette.setColor(
            QPalette.ColorRole.Window, QColor("#272727" if isDarkTheme() else "#f9f9f9")
        )
        self.setPalette(palette)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        title = SubtitleLabel(name, self)
        title.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(title)
        self.status = paragraph(tr("Script running") if live else "", self)
        layout.addWidget(self.status)
        self.metadata = paragraph("", self)
        self.metadata.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.details_scroll = SingleDirectionScrollArea(self)
        self.details_scroll.setWidgetResizable(True)
        self.details_scroll.enableTransparentBackground()
        self.details_scroll.setWidget(self.metadata)
        layout.addWidget(self.details_scroll)
        self.details_scroll.hide()
        self.output_heading = StrongBodyLabel(tr("Output"), self)
        layout.addWidget(self.output_heading)
        self.console = PlainTextEdit(self)
        self.console.setReadOnly(True)
        self.console.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.console.setPlaceholderText(tr("No command output available."))
        layout.addWidget(self.console, 1)
        self.output_heading.setVisible(live)
        self.console.setVisible(live)
        close = PushButton(tr("Close"), self)
        close.clicked.connect(self.close)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        self.output_size = 0

    def append_output(self, chunk: str):
        remaining = 1_000_000 - self.output_size
        if remaining <= 0:
            return
        self.console.moveCursor(QTextCursor.MoveOperation.End)
        self.console.insertPlainText(chunk[:remaining])
        self.console.ensureCursorVisible()
        self.output_size += min(remaining, len(chunk))

    def show_result(self, run: RunRecord):
        self.status.setText(tr("Script completed") if run.success else tr("Script failed"))
        rows = [
            (tr("Date and time"), run.date),
            (tr("Run"), tr(TRIGGER_NAMES[run.trigger]) if run.trigger else tr("Manually")),
            (tr("Duration"), tr("{seconds:.2f} s", seconds=run.duration)),
            (tr("Action"), tr(run.action) if run.action else ""),
            (tr("Catalogue"), run.catalogue),
            (tr("Snapshot"), run.snapshot),
            (tr("Target"), run.target),
            (tr("Recovery copies"), "\n".join(run.recovery_paths)),
            (tr("Working directory"), run.working_directory),
            (tr("Command sequence"), "\n".join(run.commands)),
            (tr("Exit code"), str(run.code) if run.code is not None else ""),
            (tr("Error"), run.reason),
            (tr("Output"), tr("Output was truncated.") if run.output_truncated else ""),
        ]
        self.metadata.setText("\n".join(f"{label}  ·  {value}" for label, value in rows if value))
        self.console.setPlainText(run.output)
        has_console = bool(run.output) or run.action == "Shell commands"
        self.details_scroll.show()
        self.details_scroll.setMaximumHeight(190 if has_console else 460)
        self.output_heading.setVisible(has_console)
        self.console.setVisible(has_console)

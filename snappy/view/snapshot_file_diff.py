"""Read-only, aligned display of a file in the snapshot and on disk."""

from collections.abc import Iterable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QTextCursor, QTextFormat
from PySide6.QtWidgets import QDialog, QPlainTextEdit, QSplitter, QTextEdit, QVBoxLayout, QWidget
from qfluentwidgets import (
    FluentStyleSheet,
    PlainTextEdit,
    PushButton,
    SubtitleLabel,
    TitleLabel,
    isDarkTheme,
)

from snappy.application.i18n import tr


class SnapshotFileDiffDialog(QDialog):
    """Show pre-aligned text with synchronized vertical scrolling."""

    def __init__(
        self,
        relative_path: str,
        snapshot_lines: Iterable[tuple[str | None, bool]],
        local_lines: Iterable[tuple[str | None, bool]],
        parent: QWidget,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("File differences"))
        self.resize(1060, 650)
        FluentStyleSheet.DIALOG.apply(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        title = TitleLabel(relative_path, self)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        layout.addWidget(title)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        dark = isDarkTheme()
        archived = self._pane(
            splitter,
            tr("Snapshot version"),
            snapshot_lines,
            QColor("#5b3038" if dark else "#ffe3e6"),
        )
        local = self._pane(
            splitter, tr("Local version"), local_lines, QColor("#254c3c" if dark else "#d7f4e3")
        )
        archived.verticalScrollBar().valueChanged.connect(local.verticalScrollBar().setValue)
        local.verticalScrollBar().valueChanged.connect(archived.verticalScrollBar().setValue)
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([500, 500])
        layout.addWidget(splitter, 1)

        close = PushButton(tr("Close"), self)
        close.clicked.connect(self.accept)
        close.setDefault(True)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)

    @staticmethod
    def _pane(
        splitter: QSplitter,
        heading: str,
        lines: Iterable[tuple[str | None, bool]],
        highlight: QColor,
    ) -> PlainTextEdit:
        pane = QWidget()
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(SubtitleLabel(heading, pane))

        editor = PlainTextEdit(pane)
        editor.setReadOnly(True)
        editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        editor.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        editor.setAccessibleName(heading)
        rendered = []
        changed_rows = []
        line_number = 0
        for row, (text, changed) in enumerate(lines):
            if text is None:
                rendered.append("")
                continue
            line_number += 1
            rendered.append(f"{line_number:>4}  {text}")
            if changed:
                changed_rows.append(row)

        editor.setPlainText("\n".join(rendered))
        selections = []
        for row in changed_rows:
            selection = QTextEdit.ExtraSelection()
            selection.cursor = QTextCursor(editor.document().findBlockByNumber(row))
            selection.format.setBackground(highlight)
            selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            selections.append(selection)
        editor.setExtraSelections(selections)
        layout.addWidget(editor, 1)
        splitter.addWidget(pane)
        return editor

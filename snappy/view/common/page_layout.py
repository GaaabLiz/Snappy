"""Shared title, subtitle, and content layout for Snappy screens."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, SubtitleLabel


class PageLayoutWidget(QWidget):
    """Place arbitrary content below a heading with optional trailing controls."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        content: QWidget,
        parent: QWidget | None = None,
        *,
        header_actions: QWidget | None = None,
    ):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)

        header = QHBoxLayout()
        header.setSpacing(12)
        headings = QVBoxLayout()
        headings.setSpacing(4)
        for label in (SubtitleLabel(title, self), CaptionLabel(subtitle, self)):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            headings.addWidget(label)
        header.addLayout(headings, 1)
        if header_actions is not None:
            header.addWidget(header_actions, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)
        layout.addWidget(content, 1)

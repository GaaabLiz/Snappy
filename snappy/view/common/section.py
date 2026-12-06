"""Reusable section heading and content layout for Snappy views."""

from collections.abc import Sequence

from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, SubtitleLabel


class SectionWidget(QWidget):
    """Group related cards under one consistently styled heading."""

    def __init__(
        self,
        title: str,
        parent: QWidget | None = None,
        *,
        cards: Sequence[QWidget] = (),
        empty_text: str | None = None,
        spacing: int = 10,
    ):
        super().__init__(parent)
        self.layout_root = QVBoxLayout(self)
        self.layout_root.setContentsMargins(0, 0, 0, 0)
        self.layout_root.setSpacing(spacing)

        self.heading = SubtitleLabel(title, self)
        self.heading.setWordWrap(True)
        self.layout_root.addWidget(self.heading)

        self.empty: CaptionLabel | None = None
        if empty_text is not None:
            self.empty = CaptionLabel(empty_text, self)
            self.empty.setWordWrap(True)
            self.layout_root.addWidget(self.empty)

        self.card_layout = QVBoxLayout()
        self.card_layout.setSpacing(spacing)
        self.layout_root.addLayout(self.card_layout)
        for card in cards:
            self.add_card(card)
        self.layout_root.addStretch()

    def clear(self) -> None:
        """Remove dynamic cards and restore the optional empty-state message."""
        while (item := self.card_layout.takeAt(0)) is not None:
            if (card := item.widget()) is not None:
                card.hide()
                card.deleteLater()
        if self.empty is not None:
            self.empty.show()

    def add_card(self, card: QWidget) -> None:
        """Add a card and hide the empty-state message when present."""
        if self.empty is not None:
            self.empty.hide()
        self.card_layout.addWidget(card)

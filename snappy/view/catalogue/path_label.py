from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    setFont,
)


class ClickablePathLabel(BodyLabel):
    """Show a catalogue path with a subtle hover state and click signal."""

    signal_clicked = Signal()

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setText(text)
        setFont(self, 12)
        self._normal_font = QFont(self.font())
        self._pressed = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, event):
        hover_font = QFont(self._normal_font)
        hover_font.setUnderline(True)
        self.setFont(hover_font)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setFont(QFont(self._normal_font))
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        self._pressed = event.button() == Qt.MouseButton.LeftButton
        if self._pressed:
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        clicked = (
            self._pressed
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        )
        self._pressed = False
        if clicked:
            self.signal_clicked.emit()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

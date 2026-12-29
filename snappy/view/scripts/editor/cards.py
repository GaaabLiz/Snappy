"""Canvas nodes and validation issue cards."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
)
from qfluentwidgets import (
    BodyLabel,
    FluentIcon,
    isDarkTheme,
)

from snappy.application.palette import AppColor
from snappy.view.scripts.editor.canvas import CanvasCard


class ScriptNodeCard(CanvasCard):
    """Clickable script node card with a Fluent accent outline when selected."""

    def __init__(self, *, trigger: bool, has_ports=False):
        super().__init__()
        self.has_error = False
        self.trigger = trigger
        self.corner_radius = 36 if trigger else 14
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setMinimumHeight(98 if has_ports else 72)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setBorderRadius(self.corner_radius)
        self._selected = False

    def set_selected(self, selected: bool):
        self._selected = selected
        self.setBackgroundColor(self._normalBackgroundColor())
        self.update()

    def _normalBackgroundColor(self):
        if getattr(self, "_selected", False):
            return QColor("#27272d" if isDarkTheme() else "#eeeef3")
        if isDarkTheme():
            return QColor("#151515")
        return super()._normalBackgroundColor()

    def paintEvent(self, e: QPaintEvent) -> None:
        super().paintEvent(e)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = (
            AppColor.SCRIPT_RED.color()
            if self.has_error
            else QColor("#77777f" if isDarkTheme() else "#9a9aa2")
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 2))
        painter.drawRoundedRect(
            self.rect().adjusted(2, 2, -2, -2), self.corner_radius, self.corner_radius
        )


class ScriptIssueCard(QPushButton):
    """Wrap a complete validation message in a keyboard-accessible card."""

    def __init__(self, message, parent):
        super().__init__(parent)
        self.setAccessibleName(message)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 12, 12, 12)
        row.setSpacing(10)
        icon = QLabel(self)
        icon.setPixmap(FluentIcon.INFO.icon(color=AppColor.SCRIPT_RED.color()).pixmap(18, 18))
        self.message = BodyLabel(message, self)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setMinimumWidth(0)
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        arrow = QLabel(self)
        arrow.setPixmap(
            FluentIcon.CHEVRON_RIGHT.icon(color=AppColor.MUTED_LABEL.color()).pixmap(14, 14)
        )
        for widget in (icon, self.message, arrow):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.message, 1)
        row.addWidget(arrow, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setStyleSheet(
            f"ScriptIssueCard {{ background: {AppColor.CARD_SURFACE.css()};"
            f" border: 1px solid {AppColor.CARD_BORDER.css()}; border-radius: 8px; }}"
            f"ScriptIssueCard:hover {{ background: {AppColor.SCRIPT_RED_TILE.css()}; }}"
            f"ScriptIssueCard:focus {{ border-color: {AppColor.ACCENT.css()}; }}"
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = max(1, event.size().width() - 76)
        height = max(18, self.message.heightForWidth(width)) + 24
        self.setMinimumHeight(height)

    def sizeHint(self):
        layout = self.layout()
        return layout.sizeHint() if layout is not None else super().sizeHint()

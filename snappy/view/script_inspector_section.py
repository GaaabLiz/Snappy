"""Shared collapsible sections for the script inspector."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import IconWidget, StrongBodyLabel, qconfig
from qfluentwidgets.components.settings.expand_setting_card import ExpandButton

from snappy.application.palette import AppColor


class ScriptInspectorSection(QWidget):
    """Collapsible sidebar group with Fluent fields and a keyboard-accessible header."""

    def __init__(self, parent, title, icon, *, expanded=False):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        self.header = QWidget(self)
        row = QHBoxLayout(self.header)
        row.setContentsMargins(12, 9, 10, 9)
        label = StrongBodyLabel(title, self.header)
        glyph = IconWidget(icon, self.header)
        glyph.setFixedSize(18, 18)
        row.addWidget(glyph)
        row.addWidget(label, 1)
        self.toggle = ExpandButton(self.header)
        self.toggle.setAccessibleName(title)
        self.toggle.setToolTip(title)
        row.addWidget(self.toggle)
        layout.addWidget(self.header)
        self.body = QWidget(self)
        self.fields = QVBoxLayout(self.body)
        self.fields.setContentsMargins(12, 14, 12, 14)
        self.fields.setSpacing(12)
        layout.addWidget(self.body)
        self.toggle.clicked.connect(lambda: self.set_expanded(self.body.isHidden()))
        qconfig.themeChanged.connect(self._theme_changed)
        self.set_expanded(expanded)

    def set_expanded(self, expanded: bool):
        self.body.setVisible(expanded)
        self.toggle.setExpand(expanded)
        self.update()

    def _theme_changed(self, *_):
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bounds = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        outline = QPainterPath()
        outline.addRoundedRect(bounds, 7, 7)
        border = AppColor.SCRIPT_INSPECTOR_BORDER.color()
        # Paint both fills inside the same outline so the header meets the border.
        painter.fillPath(outline, AppColor.SCRIPT_INSPECTOR_HEADER.color())
        if not self.body.isHidden():
            divider = self.body.y()
            painter.save()
            painter.setClipPath(outline)
            painter.fillRect(
                QRectF(0, divider, self.width(), self.height() - divider),
                AppColor.CARD_SURFACE.color(),
            )
            painter.setPen(QPen(border, 1))
            painter.drawLine(1, divider, self.width() - 1, divider)
            painter.restore()
        painter.setPen(QPen(border, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(outline)

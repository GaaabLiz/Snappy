"""Choice cards and event labels used by the script editor."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    IconWidget,
    RadioButton,
    SimpleCardWidget,
    StrongBodyLabel,
)

from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.domain import script_definitions as d

EVENTS = (
    (
        d.EventType.SNAPSHOT_INSTALLED,
        FluentIcon.DOWNLOAD,
        "Snapshot installed",
        "Snapshot installed.",
    ),
    (
        d.EventType.SNAPSHOT_CREATED,
        FluentIcon.ADD,
        "Snapshot created",
        "A new snapshot is created.",
    ),
    (
        d.EventType.SNAPSHOT_EDITED,
        FluentIcon.EDIT,
        "Snapshot modified",
        "A snapshot is modified.",
    ),
    (
        d.EventType.SNAPSHOT_DELETED,
        FluentIcon.DELETE,
        "Snapshot deleted",
        "A snapshot is removed.",
    ),
    (
        d.EventType.SNAPSHOT_DUPLICATED,
        FluentIcon.COPY,
        "Snapshot duplicated",
        "A snapshot is duplicated.",
    ),
    (
        d.EventType.LOCAL_FOLDERS_UPDATED,
        FluentIcon.SYNC,
        "Local folders updated",
        "Associated folders change.",
    ),
    (
        d.EventType.BACKUP_CREATED,
        FluentIcon.SAVE,
        "Manual backup created",
        "A manual backup is created.",
    ),
    (
        d.EventType.BACKUP_DELETED,
        FluentIcon.REMOVE,
        "Manual backup deleted",
        "A manual backup is removed.",
    ),
)


def event_label(event):
    return next((tr(title) for value, _, title, _ in EVENTS if value is event), str(event))


class TriggerChoiceCard(SimpleCardWidget):
    """A radio choice presented as an icon, title, explanation, and card."""

    def __init__(self, icon, title: str, description: str, parent: QWidget):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(70)
        self.setMaximumHeight(92)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setBorderRadius(6)
        self._selected = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)
        self.icon = IconWidget(icon, self)
        self.icon.setFixedSize(20, 20)
        self.icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)

        text = QWidget(self)
        text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        text_layout = QVBoxLayout(text)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(3)
        self.title = StrongBodyLabel(title, text)
        self.description = CaptionLabel(description, text)
        self.description.setWordWrap(True)
        text_layout.addWidget(self.title)
        text_layout.addWidget(self.description)
        layout.addWidget(text, 1)

        self.radio = RadioButton(self)
        self.radio.setAccessibleName(f"{title}. {description}")
        self.radio.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect)
        layout.addWidget(self.radio, 0, Qt.AlignmentFlag.AlignVCenter)
        self.clicked.connect(lambda: self.radio.setChecked(True))

    def set_selected(self, selected: bool):
        self._selected = selected
        if self.radio.isChecked() != selected:
            self.radio.setChecked(selected)
        self.update()

    def paintEvent(self, e: QPaintEvent) -> None:
        super().paintEvent(e)
        if self._selected:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(AppColor.ACCENT.color(), 2))
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)

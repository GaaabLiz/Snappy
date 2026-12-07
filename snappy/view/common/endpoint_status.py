"""Local compatibility card for pylizlib releases before EndpointStatusCard."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    FluentIconBase,
    SimpleCardWidget,
    StrongBodyLabel,
    ToolButton,
)

from pylizlib.qtfw.ui.dashboard import AccentIcon

type ThemeColors = tuple[QColor, QColor]


class EndpointStatusCard(SimpleCardWidget):
    """Show a service status and copyable endpoint with responsive layout."""

    endpoint_copied = Signal(str)

    def __init__(
        self,
        service_name: str,
        endpoint_caption: str,
        parent: QWidget | None = None,
        *,
        icon: FluentIconBase = FluentIcon.LINK,
        icon_colors: ThemeColors | None = None,
        copy_label: str = "Copy endpoint",
        compact_breakpoint: int = 720,
    ):
        super().__init__(parent)
        self.setBorderRadius(12)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._endpoint = ""
        self._compact_breakpoint = compact_breakpoint
        self._compact: bool | None = None

        self.content_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.content_layout.setContentsMargins(16, 14, 16, 14)
        self.content_layout.setSpacing(14)

        self.service_section = QWidget(self)
        service_layout = QHBoxLayout(self.service_section)
        service_layout.setContentsMargins(0, 0, 0, 0)
        service_layout.setSpacing(12)
        service_layout.addWidget(AccentIcon(icon, self.service_section, colors=icon_colors, size=24))
        service_labels = QVBoxLayout()
        service_labels.setContentsMargins(0, 0, 0, 0)
        service_labels.setSpacing(4)
        self.service_label = StrongBodyLabel(service_name, self.service_section)
        self.service_label.setWordWrap(True)
        self.service_label.setMinimumWidth(0)
        self.service_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.status_label = StrongBodyLabel(self.service_section)
        self.status_label.setWordWrap(True)
        self.status_label.setMinimumWidth(0)
        self.status_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        service_labels.addWidget(self.service_label)
        service_labels.addWidget(self.status_label)
        service_layout.addLayout(service_labels, 1)
        self.content_layout.addWidget(self.service_section)

        self.separator = QFrame(self)
        self.separator.setFrameShadow(QFrame.Shadow.Sunken)
        self.separator.setLineWidth(1)
        self.content_layout.addWidget(self.separator)

        self.endpoint_section = QWidget(self)
        endpoint_layout = QHBoxLayout(self.endpoint_section)
        endpoint_layout.setContentsMargins(0, 0, 0, 0)
        endpoint_layout.setSpacing(20)
        endpoint_labels = QVBoxLayout()
        endpoint_labels.setContentsMargins(0, 0, 0, 0)
        endpoint_labels.setSpacing(4)
        self.endpoint_caption = CaptionLabel(endpoint_caption, self.endpoint_section)
        self.endpoint_label = StrongBodyLabel(self.endpoint_section)
        self.endpoint_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.endpoint_label.setWordWrap(True)
        self.endpoint_label.setMinimumWidth(0)
        self.endpoint_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        endpoint_labels.addWidget(self.endpoint_caption)
        endpoint_labels.addWidget(self.endpoint_label)
        endpoint_layout.addLayout(endpoint_labels, 1)
        self.copy_button = ToolButton(FluentIcon.COPY, self.endpoint_section)
        self.copy_button.setFixedSize(32, 32)
        self.copy_button.setToolTip(copy_label)
        self.copy_button.setAccessibleName(copy_label)
        self.copy_button.clicked.connect(lambda: self._copy_endpoint())
        endpoint_layout.addWidget(self.copy_button, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.content_layout.addWidget(self.endpoint_section, 1)
        self._set_compact(self.width() < self._compact_breakpoint)

    def set_status(self, status: str, colors: ThemeColors) -> None:
        self.status_label.setText(f"● {status}" if status else "")
        self.status_label.setTextColor(*colors)

    def set_endpoint(self, endpoint: str) -> None:
        self._endpoint = endpoint
        self.endpoint_label.setText(endpoint)
        self.endpoint_label.setToolTip(endpoint)

    def _copy_endpoint(self) -> None:
        QApplication.clipboard().setText(self._endpoint)
        self.endpoint_copied.emit(self._endpoint)

    def _set_compact(self, compact: bool) -> None:
        if self._compact == compact:
            return
        self._compact = compact
        if compact:
            self.content_layout.setDirection(QBoxLayout.Direction.TopToBottom)
            self.separator.setFrameShape(QFrame.Shape.HLine)
            self.separator.setMinimumWidth(0)
            self.separator.setMaximumWidth(16777215)
            self.separator.setFixedHeight(1)
            self.separator.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        else:
            self.content_layout.setDirection(QBoxLayout.Direction.LeftToRight)
            self.separator.setFrameShape(QFrame.Shape.VLine)
            self.separator.setFixedSize(1, 58)
            self.separator.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._set_compact(event.size().width() < self._compact_breakpoint)

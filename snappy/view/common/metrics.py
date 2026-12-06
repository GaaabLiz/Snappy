"""Compact metric panels shared by Snappy views."""

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, SubtitleLabel, isDarkTheme, qconfig, setFont


class MetricsPanel(QFrame):
    """Display labeled values in a Fluent surface."""

    def __init__(
        self,
        metrics: Sequence[tuple[str, str]],
        parent: QWidget | None = None,
        *,
        values_on_top: bool = False,
        separators: bool = False,
        value_size: int | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("snappyMetricsPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.value_labels: list[SubtitleLabel] = []

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)
        for index, (label_text, initial_value) in enumerate(metrics):
            column = QVBoxLayout()
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(4)
            label = CaptionLabel(label_text, self)
            value = SubtitleLabel(initial_value, self)
            if value_size is not None:
                setFont(value, value_size)
            self.value_labels.append(value)
            if values_on_top:
                column.addWidget(value)
                column.addWidget(label)
            else:
                column.addWidget(label)
                column.addWidget(value)
            row.addLayout(column, 1)

            if separators and index < len(metrics) - 1:
                separator = QFrame(self)
                separator.setObjectName("snappyMetricsSeparator")
                separator.setFixedWidth(1)
                separator.setMinimumHeight(42)
                separator.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
                row.addWidget(separator, 0, Qt.AlignmentFlag.AlignVCenter)

        qconfig.themeChanged.connect(self._apply_theme)
        self._apply_theme()

    def set_values(self, values: Sequence[str]) -> None:
        """Replace all displayed values."""
        if len(values) != len(self.value_labels):
            raise ValueError("The number of values must match the number of metrics.")
        for label, value in zip(self.value_labels, values):
            label.setText(value)

    def _apply_theme(self, *_):
        if isDarkTheme():
            surface, border = "#252527", "#3b3b40"
        else:
            surface, border = "#ffffff", "#d9d9df"
        self.setStyleSheet(
            "QFrame#snappyMetricsPanel {"
            f"background-color: {surface}; border: 1px solid {border}; border-radius: 12px;"
            "}"
            "QFrame#snappyMetricsSeparator {"
            f"background-color: {border}; border: none;"
            "}"
        )

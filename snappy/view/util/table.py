"""Common Fluent appearance and column layout for Snappy tables."""

from collections.abc import Sequence

from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QWidget
from qfluentwidgets import TableView, TableWidget


class _TablePresentation:
    """Apply the Catalogue table defaults to either Qt storage model."""

    @staticmethod
    def configure(table: TableView | TableWidget):
        table.setBorderVisible(True)
        table.setBorderRadius(8)
        table.setWordWrap(False)
        table.verticalHeader().hide()
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionsMovable(True)
        header.setFirstSectionMovable(True)

    @staticmethod
    def fit(table: TableView | TableWidget, weights: Sequence[float]):
        width = table.viewport().width()
        visible = [
            (column, weight)
            for column, weight in enumerate(weights[: table.horizontalHeader().count()])
            if not table.isColumnHidden(column)
        ]
        total = sum(weight for _, weight in visible)
        if width <= 0 or total <= 0:
            return

        remaining = width
        for column, weight in visible[:-1]:
            section_width = int(width * weight / total)
            table.setColumnWidth(column, section_width)
            remaining -= table.columnWidth(column)
        table.setColumnWidth(
            visible[-1][0], max(remaining, table.horizontalHeader().minimumSectionSize())
        )


class SnappyTableView(TableView):
    """Standard table for pages backed by a Qt model."""

    def __init__(self, parent: QWidget, *, column_weights: Sequence[float] = ()):
        self._column_weights = tuple(column_weights)
        super().__init__(parent)
        _TablePresentation.configure(self)

    def set_column_weights(self, weights: Sequence[float]):
        self._column_weights = tuple(weights)
        self.fit_columns()

    def fit_columns(self):
        _TablePresentation.fit(self, self._column_weights)

    def resizeEvent(self, e: QResizeEvent):
        super().resizeEvent(e)
        self.fit_columns()


class SnappyTableWidget(TableWidget):
    """Standard table for small item-based forms and reports."""

    def __init__(self, parent: QWidget, *, column_weights: Sequence[float]):
        self._column_weights = tuple(column_weights)
        super().__init__(parent)
        _TablePresentation.configure(self)

    def resizeEvent(self, e: QResizeEvent):
        super().resizeEvent(e)
        _TablePresentation.fit(self, self._column_weights)

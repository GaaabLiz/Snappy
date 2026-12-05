"""Snappy's default adapters for reusable Fluent table templates."""

from collections.abc import Sequence
from dataclasses import replace

from pylizlib.qtfw.ui import (
    FluentColumnWeightedTableView,
    FluentColumnWeightedTableWidget,
    FluentTableOptions,
)
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QWidget

SNAPPY_TABLE_OPTIONS = FluentTableOptions(
    border_visible=True,
    border_radius=8,
    word_wrap=False,
    horizontal_header_visible=True,
    vertical_header_visible=False,
    selection_behavior=QAbstractItemView.SelectionBehavior.SelectRows,
    selection_mode=QAbstractItemView.SelectionMode.SingleSelection,
    edit_triggers=QAbstractItemView.EditTrigger.NoEditTriggers,
    horizontal_header_resize_mode=QHeaderView.ResizeMode.Interactive,
    columns_movable=True,
    first_column_movable=True,
)


def _options_for_table(
    options: FluentTableOptions | None,
    column_weights: Sequence[float] | None,
) -> FluentTableOptions:
    """Apply Snappy defaults while keeping per-table overrides simple."""
    if options is None:
        return replace(
            SNAPPY_TABLE_OPTIONS,
            column_weights=tuple(column_weights or ()),
        )
    if column_weights is not None:
        return replace(options, column_weights=tuple(column_weights))
    return options


class SnappyTableView(FluentColumnWeightedTableView):
    """Snappy's configurable default table backed by a Qt model."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        column_weights: Sequence[float] | None = None,
        options: FluentTableOptions | None = None,
    ):
        super().__init__(parent, options=_options_for_table(options, column_weights))


class SnappyTableWidget(FluentColumnWeightedTableWidget):
    """Snappy's configurable default item-based table."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        column_weights: Sequence[float] | None = None,
        options: FluentTableOptions | None = None,
    ):
        super().__init__(parent, options=_options_for_table(options, column_weights))


__all__ = ["SNAPPY_TABLE_OPTIONS", "SnappyTableView", "SnappyTableWidget"]

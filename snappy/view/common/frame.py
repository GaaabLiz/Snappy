"""Snappy defaults for the reusable Fluent scroll frame."""

from pylizlib.qtfw.ui import StatefulScrollFrame
from PySide6.QtWidgets import QWidget

from snappy.application.i18n import tr


class SnappyQFrame(StatefulScrollFrame):
    """Scrollable Snappy page with localized update and wait labels."""

    def __init__(self, name: str, parent: QWidget | None = None, subtitle: str = ""):
        super().__init__(name, parent, subtitle, translate=tr)


__all__ = ["SnappyQFrame"]

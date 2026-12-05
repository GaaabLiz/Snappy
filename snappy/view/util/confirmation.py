"""Display the shared Fluent confirmation with Snappy translations."""

from collections.abc import Sequence

from pylizlib.qtfw.ui.confirmation import ConfirmationSection as ConfirmationSection
from pylizlib.qtfw.ui.confirmation import OperationConfirmationDialog as FluentConfirmation
from PySide6.QtWidgets import QWidget

from snappy.application.i18n import tr


class OperationConfirmationDialog(FluentConfirmation):
    def __init__(self, sections, title, description, action, parent):
        super().__init__(sections, title, description, action, parent, cancel_text=tr("Cancel"))


def confirm_operation(
    parent: QWidget,
    title: str,
    description: str,
    action: str,
    sections: Sequence[ConfirmationSection],
) -> bool:
    """Return whether the user accepted the displayed operation."""
    return bool(OperationConfirmationDialog(sections, title, description, action, parent).exec())

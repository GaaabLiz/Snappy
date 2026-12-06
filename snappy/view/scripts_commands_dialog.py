"""Manage script commands."""

from pylizlib.qtfw.ui.forms import DefinitionsDialog

from snappy.application.i18n import tr
from snappy.model.script_management.domain import Command


class CommandsDialog(DefinitionsDialog[Command]):
    def __init__(self, parent, items, edit, validate):
        super().__init__(
            tr("Manage commands"),
            parent,
            items,
            lambda item: item.name,
            edit,
            validate,
            translate=tr,
        )

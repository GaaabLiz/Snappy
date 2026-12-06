"""Manage script variables."""

from pylizlib.qtfw.ui.forms import DefinitionsDialog

from snappy.application.i18n import tr
from snappy.model.script_management.domain import Variable


class VariablesDialog(DefinitionsDialog[Variable]):
    def __init__(self, parent, items, edit, validate):
        super().__init__(
            tr("Manage variables"),
            parent,
            items,
            lambda item: item.key,
            edit,
            validate,
            translate=tr,
        )

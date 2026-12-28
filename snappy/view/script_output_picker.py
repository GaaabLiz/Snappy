"""Icon menu for inserting the outputs compatible with one action field."""

from qfluentwidgets import Action, FluentIcon, RoundMenu, TextEdit, ToolButton

from snappy.application.i18n import tr
from snappy.core.scripts import domain as d
from snappy.core.scripts.graph import inputs, outputs
from snappy.model.script_management.node_data import available_outputs

OUTPUT_LABELS = {
    "value": "Value",
    "output": "Command output",
    "exit_code": "Exit code",
    "path": "File path",
    "changed": "File changed",
    "archive": "Backup archive",
    "directory": "Extraction directory",
}


class OutputPicker(ToolButton):
    def __init__(self, editor, parent):
        super().__init__(parent)
        self.setIcon(FluentIcon.LINK)
        self.editor = editor
        self._menu = None
        self.clicked.connect(self._show_menu)
        self.options: dict[str, d.OutputReference] = {}
        self.setAccessibleName(tr("Insert output"))
        self.setToolTip(tr("Insert output"))
        self.setFixedSize(36, 36)
        self.hide()

    def set_source(self, script, node, field):
        self.options = available_outputs(script, node, field) if script else {}
        old = self.menu()
        menu = RoundMenu(parent=self)
        nodes = {item.id: item for item in script.nodes} if script else {}
        for alias, reference in self.options.items():
            source = nodes[reference.node_id]
            name = tr(OUTPUT_LABELS[reference.output])
            value_type = outputs(source)[reference.output]
            type_name = tr(
                "Local path"
                if value_type is d.NodeValueType.PATH
                else value_type.value.capitalize()
            )
            action = Action(f"{source.name} · {name} ({reference.output}) · {type_name}", menu)
            action.setData(reference)
            action.triggered.connect(
                lambda _=False, token="{{" + alias + "}}": self._insert(
                    token, inputs(node)[field] is d.NodeValueType.STRING
                )
            )
            menu.addAction(action)
        self._menu = menu
        self.setVisible(bool(self.options))
        if old is not None:
            old.deleteLater()

    def menu(self):
        return self._menu

    def _show_menu(self):
        if self._menu is not None and self.options:
            self._menu.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def _insert(self, token, mixed):
        if isinstance(self.editor, TextEdit):
            if mixed:
                self.editor.insertPlainText(token)
            else:
                self.editor.setPlainText(token)
        elif mixed:
            self.editor.insert(token)
        else:
            self.editor.setText(token)

"""Manage command or variable definitions through one private draft."""

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    InfoBadge,
    ListWidget,
    PrimaryPushButton,
    PushButton,
    RoundMenu,
    SearchLineEdit,
    SimpleCardWidget,
    SingleDirectionScrollArea,
    StrongBodyLabel,
    TransparentToolButton,
)

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import (
    AutomationChoiceRequired,
    DefinitionDraft,
    DefinitionInUse,
)
from snappy.model.script_management.definition_store import (
    DefinitionKind,
    RevisionConflict,
    SnapshotConflict,
    definition_key,
)
from snappy.view.command_definition_editor import CommandDefinitionEditor
from snappy.view.common.dialogs import choose_three
from snappy.view.dependency_review import DependencyReviewDialog
from snappy.view.variable_definition_editor import VariableDefinitionEditor
from snappy.view.variable_info_dialog import VariableInfoDialog


class DefinitionManagerDialog(FormDialog):
    """Edit one resource list and save its draft only after confirmation.

    The command manager keeps its list-and-actions layout. Profile variables
    use a searchable card list; adding, editing, and removing them updates the
    current draft immediately, and the sole close button saves or keeps those
    changes according to the owner of the draft.
    """

    export_requested = Signal(object)
    import_requested = Signal()

    def __init__(
        self,
        parent: QWidget,
        draft: DefinitionDraft,
        kind: DefinitionKind,
        *,
        save_on_accept: bool = True,
        shareable: bool = False,
    ):
        if kind not in (DefinitionKind.VARIABLE, DefinitionKind.COMMAND):
            raise ValueError("Only variables and commands have definition editors")
        self._variable_card_mode = kind is DefinitionKind.VARIABLE and not shareable
        title = tr("Manage variables") if self._variable_card_mode else tr("Manage definitions")
        super().__init__(title, parent, translate=tr)
        if self._variable_card_mode:
            self.widget.setMinimumWidth(940)
            self.widget.setMaximumWidth(1000)
        elif save_on_accept and not shareable:
            self.widget.setMaximumWidth(600)
        self.draft = draft
        self.import_checks = []
        self._initial_changes = dict(draft.changes)
        self._initial_removals = dict(draft.removals)
        if not self._variable_card_mode:
            self.rejected.connect(self._restore_draft)
        self.kind = kind
        self.save_on_accept = save_on_accept
        self.shareable = shareable

        if self._variable_card_mode:
            self._setup_variable_cards()
        else:
            self._setup_definition_list()

    def _setup_definition_list(self):
        """Build the existing compact command and repository definition UI."""
        self.list = ListWidget(self)
        self.add_button = PushButton(tr("Add"), self)
        self.edit_button = PushButton(tr("Edit"), self)
        self.remove_button = PushButton(tr("Remove"), self)
        self.export_button = PushButton(tr("Export"), self)
        self.import_button = PushButton(tr("Import"), self)
        self.import_button.setVisible(self.save_on_accept and not self.shareable)
        self.export_button.setVisible(self.save_on_accept and not self.shareable)
        form = self.form()
        form.addRow(self.list)
        self.action_buttons_widget = QWidget(self)
        self.action_buttons_layout = QHBoxLayout(self.action_buttons_widget)
        self.action_buttons_layout.setContentsMargins(0, 0, 0, 0)
        self.action_buttons_layout.setSpacing(8)
        self.action_buttons = (
            self.add_button,
            self.edit_button,
            self.remove_button,
            self.export_button,
            self.import_button,
        )
        for button in self.action_buttons:
            self.action_buttons_layout.addWidget(button)
        self.action_buttons_layout.addStretch(1)
        form.addRow(self.action_buttons_widget)
        self.list.currentRowChanged.connect(self._selection)
        self.add_button.clicked.connect(self._add)
        self.edit_button.clicked.connect(self._edit)
        self.remove_button.clicked.connect(self._remove)
        self.export_button.clicked.connect(self._export)
        self.import_button.clicked.connect(self.import_requested.emit)
        self._refresh()

    def _setup_variable_cards(self):
        """Create the shared variable manager shown from both script views."""
        form = self.form()
        header = QWidget(self)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        self.subtitle = CaptionLabel(
            tr("Variables shared across this Snappy profile's scripts."), header
        )
        self.subtitle.setWordWrap(True)
        header_layout.addWidget(self.subtitle, 1)
        self.import_menu_button = TransparentToolButton(FluentIcon.MORE, header)
        self.import_menu_button.setFixedSize(32, 32)
        self.import_menu_button.setAccessibleName(tr("More variable actions"))
        self.import_menu_button.setToolTip(tr("More variable actions"))
        self.import_menu = RoundMenu(parent=self)
        self.import_action = Action(FluentIcon.DOWNLOAD, tr("Import"), self.import_menu)
        self.import_action.triggered.connect(self.import_requested.emit)
        self.import_menu.addAction(self.import_action)
        self.import_menu_button.clicked.connect(self._show_import_menu)
        self.import_menu_button.setVisible(self.save_on_accept and not self.shareable)
        header_layout.addWidget(self.import_menu_button)
        self.count_badge = InfoBadge.info(tr("{count} variables", count=0), header)
        header_layout.addWidget(self.count_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        form.addRow(header)

        controls = QWidget(self)
        controls_layout = QHBoxLayout(controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(10)
        self.search = SearchLineEdit(controls)
        self.search.setPlaceholderText(tr("Search variables by key or description"))
        self.search.setClearButtonEnabled(True)
        self.new_variable_button = PrimaryPushButton(tr("New variable"), controls, FluentIcon.ADD)
        self.new_variable_button.clicked.connect(self._add)
        controls_layout.addWidget(self.search, 1)
        controls_layout.addWidget(self.new_variable_button)
        form.addRow(controls)

        self.cards_scroll = SingleDirectionScrollArea(self)
        self.cards_scroll.setWidgetResizable(True)
        self.cards_scroll.enableTransparentBackground()
        self.cards_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards_scroll.setMinimumHeight(350)
        self.cards_scroll.setMaximumHeight(450)
        self.cards_host = QWidget(self.cards_scroll)
        self.cards_host.setObjectName("scriptVariableCards")
        self.cards_host.setStyleSheet("QWidget#scriptVariableCards { background: transparent; }")
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(1, 1, 1, 1)
        self.cards_layout.setSpacing(8)
        self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.cards_scroll.setWidget(self.cards_host)
        form.addRow(self.cards_scroll)
        self.search.textChanged.connect(self._filter_variable_cards)

        # This dialog applies variable edits as they are made, so it only has
        # one neutral close action instead of Save/Cancel confirmation buttons.
        self.yesButton.hide()
        self.cancelButton.hide()
        self.buttonLayout.addStretch(1)
        self.close_button = PushButton(tr("Close"), self.buttonGroup)
        self.close_button.clicked.connect(self._close_variable_manager)
        self.buttonLayout.addWidget(self.close_button)
        self.close_button.setFocus()
        self._refresh()

    def _show_import_menu(self):
        self.import_menu.exec(
            self.import_menu_button.mapToGlobal(QPoint(0, self.import_menu_button.height()))
        )

    def _close_variable_manager(self):
        if self.validate():
            super().accept()

    def reject(self):
        """Treat Escape and window close as the single Close action for variables."""
        if self._variable_card_mode:
            self._close_variable_manager()
            return
        super().reject()

    def closeEvent(self, event):
        if self._variable_card_mode:
            event.ignore()
            self._close_variable_manager()
            return
        super().closeEvent(event)

    def _restore_draft(self):
        """Cancel this dialog's edits without discarding the enclosing draft."""
        self.draft.changes = dict(self._initial_changes)
        self.draft.removals = dict(self._initial_removals)

    def _resources(self):
        result = {key: item.definition for key, item in self.draft.base.definitions.items()}
        result.update(self.draft.changes)
        for key in self.draft.removals:
            result.pop(key, None)
        return result

    def _refresh(self):
        if self._variable_card_mode:
            self._refresh_variable_cards()
            return
        resources = self._resources()
        self.keys = sorted(
            (key for key in resources if key.kind == self.kind), key=lambda key: key.identity
        )
        self.list.clear()
        for key in self.keys:
            item = resources[key]
            self.list.addItem(item.key if isinstance(item, d.Variable) else item.name)
        self._selection(-1)

    def _refresh_variable_cards(self):
        """Update count and standalone cards from the current variable draft."""
        resources = self._resources()
        self.keys = sorted(
            (key for key in resources if key.kind is DefinitionKind.VARIABLE),
            key=lambda key: key.identity,
        )
        self.count_badge.setText(tr("{count} variables", count=len(self.keys)))
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if widget := item.widget():
                widget.deleteLater()

        query = self.search.text().strip().casefold()
        visible_count = 0
        for key in self.keys:
            variable = resources[key]
            if not isinstance(variable, d.Variable):
                continue
            if query and (
                query not in variable.key.casefold()
                and query not in variable.description.casefold()
            ):
                continue
            self.cards_layout.addWidget(self._variable_card(key, variable))
            visible_count += 1

        if not visible_count:
            message = (
                tr("No variables defined yet.")
                if not self.keys
                else tr("No variables match your search.")
            )
            empty = CaptionLabel(message, self.cards_host)
            empty.setContentsMargins(12, 14, 12, 14)
            self.cards_layout.addWidget(empty)

    def _variable_card(self, key, variable: d.Variable) -> QWidget:
        """Build one compact card with its value and direct edit actions."""
        card = SimpleCardWidget(self.cards_host)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card.setMinimumHeight(76)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(14, 10, 12, 10)
        layout.setSpacing(14)

        definition = QWidget(card)
        definition_layout = QVBoxLayout(definition)
        definition_layout.setContentsMargins(0, 0, 0, 0)
        definition_layout.setSpacing(4)
        key_label = StrongBodyLabel(variable.key, definition)
        description_label = CaptionLabel(variable.description, definition)
        description_label.setWordWrap(True)
        description_label.setVisible(bool(variable.description))
        definition_layout.addWidget(key_label)
        definition_layout.addWidget(description_label)
        layout.addWidget(definition, 1)

        value_group = QWidget(card)
        value_layout = QHBoxLayout(value_group)
        value_layout.setContentsMargins(0, 0, 0, 0)
        value_layout.setSpacing(12)
        type_name = {
            d.VariableType.STRING: tr("String"),
            d.VariableType.NUMBER: tr("Number"),
            d.VariableType.PATH: tr("Path"),
        }[variable.type]
        type_badge = InfoBadge.info(type_name, value_group)
        value = tr("Variable value is not set") if variable.value is None else str(variable.value)
        value_label = BodyLabel(value, value_group)
        value_label.setTextFormat(Qt.TextFormat.PlainText)
        value_label.setWordWrap(False)
        value_label.setMinimumWidth(90)
        value_layout.addWidget(type_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        value_layout.addWidget(value_label, 1, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(value_group, 0)

        edit_button = TransparentToolButton(FluentIcon.EDIT, card)
        edit_button.setFixedSize(32, 32)
        edit_button.setAccessibleName(tr("Edit"))
        edit_button.setToolTip(tr("Edit"))
        edit_button.clicked.connect(lambda checked=False, identity=key: self._edit_key(identity))
        layout.addWidget(edit_button)

        options_button = TransparentToolButton(FluentIcon.MORE, card)
        options_button.setFixedSize(32, 32)
        options_button.setAccessibleName(tr("Variable options"))
        options_button.setToolTip(tr("Variable options"))
        options_menu = RoundMenu(parent=card)
        info_action = Action(FluentIcon.INFO, tr("Info"), options_menu)
        info_action.triggered.connect(lambda checked=False, identity=key: self._info_key(identity))
        export_action = Action(FluentIcon.IMAGE_EXPORT, tr("Export"), options_menu)
        export_action.setEnabled(self._can_export(key))
        export_action.setToolTip(tr("Save changes before exporting."))
        export_action.triggered.connect(
            lambda checked=False, identity=key: self._export_key(identity)
        )
        remove_action = Action(FluentIcon.DELETE, tr("Remove"), options_menu)
        remove_action.triggered.connect(
            lambda checked=False, identity=key: self._remove_key(identity)
        )
        options_menu.addAction(info_action)
        options_menu.addAction(export_action)
        options_menu.addSeparator()
        options_menu.addAction(remove_action)
        options_button.clicked.connect(
            lambda checked=False, menu=options_menu, button=options_button: menu.exec(
                button.mapToGlobal(QPoint(0, button.height()))
            )
        )
        layout.addWidget(options_button)
        return card

    def _filter_variable_cards(self, _text):
        self._refresh_variable_cards()

    def _can_export(self, key):
        return (
            key in self.draft.base.definitions
            and not self.draft.changes
            and not self.draft.removals
        )

    def _edit_key(self, key):
        resource = self._resources().get(key)
        if resource is not None:
            self._edit_resource(resource)

    def _info_key(self, key):
        resource = self._resources().get(key)
        if isinstance(resource, d.Variable):
            VariableInfoDialog(self, resource).exec()

    def _export_key(self, key):
        if self._can_export(key):
            self.export_requested.emit(key)

    def _remove_key(self, key):
        try:
            self.draft.remove(key)
        except DefinitionInUse as error:
            self.show_error(tr("Used by: ") + ", ".join(error.dependents))
            return
        self.show_error("")
        self._refresh()

    def _selection(self, row):
        selected = 0 <= row < len(self.keys)
        self.edit_button.setEnabled(selected)
        self.remove_button.setEnabled(selected)
        self.export_button.setEnabled(selected and self._can_export(self.keys[row]))
        self.export_button.setToolTip(tr("Save changes before exporting."))

    def _export(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.keys):
            self._export_key(self.keys[row])

    def _editor(self, resource=None, *, add_variable_draft=None):
        if self.kind is DefinitionKind.VARIABLE:
            return VariableDefinitionEditor(self, resource, shareable=self.shareable)
        variables = tuple(
            item for item in self._resources().values() if isinstance(item, d.Variable)
        )
        return CommandDefinitionEditor(
            self,
            variables,
            resource,
            add_variable_draft=add_variable_draft,
            shareable=self.shareable,
        )

    def _edit_resource(self, resource=None):
        pending_variables = []
        dialog = self._editor(resource, add_variable_draft=pending_variables.append)
        if dialog.exec():
            result = (
                dialog.get_variable()
                if self.kind is DefinitionKind.VARIABLE
                else dialog.get_definition()
            )
            existing = self._resources()
            keys = [definition_key(item) for item in pending_variables]
            if resource is None:
                keys.append(definition_key(result))
            if len(set(keys)) != len(keys) or any(key in existing for key in keys):
                self.show_error(tr("A definition with this identity already exists."))
                return
            previous_changes = dict(self.draft.changes)
            previous_removals = dict(self.draft.removals)
            for variable in pending_variables:
                self.draft.put(variable)
            if isinstance(result, d.Command) and not self.shareable:
                review = DependencyReviewDialog(self, result, self.draft)
                if not review.exec():
                    self.draft.changes = previous_changes
                    self.draft.removals = previous_removals
                    return
            self.draft.put(result)
            self._refresh()

    def _add(self):
        self._edit_resource()

    def _edit(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.keys):
            self._edit_resource(self._resources()[self.keys[row]])

    def _remove(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.keys):
            self._remove_key(self.keys[row])

    def validate(self) -> bool:
        if not self.save_on_accept:
            return True
        if not self.draft.changes and not self.draft.removals:
            return True
        try:
            for check in self.import_checks:
                check()
            self.draft.save()
        except AutomationChoiceRequired as error:
            message = tr("Disable automatic starts for: ") + ", ".join(error.script_ids)
            result = choose_three(self, tr("Affected scripts"), message, tr("Yes"), tr("No"))
            if result == 0:
                return False
            try:
                for check in self.import_checks:
                    check()
                self.draft.save(disable_automations=result == 1)
            except (
                ValueError,
                OSError,
                RuntimeError,
                RevisionConflict,
                SnapshotConflict,
            ) as failure:
                self.show_error(str(failure))
                return False
        except (ValueError, OSError, RuntimeError, RevisionConflict, SnapshotConflict) as failure:
            self.show_error(str(failure))
            return False
        self.show_error("")
        return True

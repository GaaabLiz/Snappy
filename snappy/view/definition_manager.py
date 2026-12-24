"""Manage command or variable definitions through one private draft."""

from html import escape

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    CaptionLabel,
    FluentIcon,
    InfoBadge,
    ListWidget,
    PrimaryPushButton,
    PushButton,
    RadioButton,
    RoundMenu,
    SearchLineEdit,
    SimpleCardWidget,
    SingleDirectionScrollArea,
    StrongBodyLabel,
    TransparentToolButton,
    themeColor,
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
from snappy.view.common.page_layout import PageLayoutWidget
from snappy.view.common.script_errors import describe_script_error
from snappy.view.dependency_review import DependencyReviewDialog
from snappy.view.variable_definition_editor import VariableDefinitionEditor
from snappy.view.variable_info_dialog import VariableInfoDialog


class DefinitionManagerDialog(FormDialog):
    """Manage reusable definitions through a private draft."""

    export_requested = Signal(object)
    import_requested = Signal()
    published = Signal()

    def __init__(
        self,
        parent: QWidget,
        draft: DefinitionDraft,
        kind: DefinitionKind,
        *,
        save_on_accept: bool = True,
        shareable: bool = False,
        publish_immediately: bool = False,
        select_command: bool = False,
        command_id: str | None = None,
    ):
        if kind not in (DefinitionKind.VARIABLE, DefinitionKind.COMMAND):
            raise ValueError("Only variables and commands have definition editors")
        if select_command and (kind is not DefinitionKind.COMMAND or save_on_accept):
            raise ValueError("Command selection must use an unpublished command draft")
        self.publish_immediately = publish_immediately
        self.select_command = select_command
        self.selected_command_id = command_id if select_command else None
        self._variable_card_mode = kind is DefinitionKind.VARIABLE and not shareable
        self._command_mode = kind is DefinitionKind.COMMAND
        self._close_only = self._variable_card_mode or publish_immediately
        self._card_mode = self._variable_card_mode or self._command_mode
        title = tr("Manage definitions")
        super().__init__(title, parent, translate=tr)
        self._command_choices = QButtonGroup(self) if select_command else None
        if self._card_mode:
            title_item = self.viewLayout.takeAt(0)
            original_title = title_item.widget() if title_item is not None else None
            if original_title is not None:
                original_title.hide()
                original_title.deleteLater()
            self.widget.setMinimumWidth(940)
            self.widget.setMaximumWidth(1000)
        elif save_on_accept and not shareable:
            self.widget.setMaximumWidth(600)
        self.draft = draft
        self.import_checks = []
        self._initial_changes = dict(draft.changes)
        self._initial_removals = dict(draft.removals)
        if not self._close_only:
            self.rejected.connect(self._restore_draft)
        self.kind = kind
        self.save_on_accept = save_on_accept
        self.shareable = shareable

        if self._card_mode:
            self._setup_cards()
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

    def _setup_cards(self):
        """Build the searchable card view for profile definitions."""
        content = QWidget(self)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(8)
        self.count_badge = InfoBadge.info(self._count_text(0), self)

        controls = QWidget(content)
        controls_layout = QHBoxLayout(controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(10)
        self.search = SearchLineEdit(controls)
        self.search.setPlaceholderText(
            tr("Search commands by name, description or command")
            if self._command_mode
            else tr("Search variables by key or description")
        )
        self.search.setClearButtonEnabled(True)
        add_button = PrimaryPushButton(
            tr("New command") if self._command_mode else tr("New variable"),
            controls,
            FluentIcon.ADD,
        )
        if not self._command_mode:
            self.new_variable_button = add_button
        self.import_button = PushButton(tr("Import"), controls, FluentIcon.DOWNLOAD)
        self.import_button.setVisible(self.save_on_accept and not self.shareable)
        add_button.clicked.connect(self._add)
        self.import_button.clicked.connect(self.import_requested.emit)
        controls_layout.addWidget(self.search, 1)
        controls_layout.addWidget(add_button)
        controls_layout.addWidget(self.import_button)
        content_layout.addWidget(controls)

        self.cards_scroll = SingleDirectionScrollArea(self)
        self.cards_scroll.setWidgetResizable(True)
        self.cards_scroll.enableTransparentBackground()
        self.cards_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards_scroll.setMinimumHeight(350)
        self.cards_scroll.setMaximumHeight(450)
        self.cards_host = QWidget(self.cards_scroll)
        self.cards_host.setObjectName("scriptDefinitionCards")
        self.cards_host.setStyleSheet("QWidget#scriptDefinitionCards { background: transparent; }")
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(1, 1, 1, 1)
        self.cards_layout.setSpacing(8)
        self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.cards_scroll.setWidget(self.cards_host)
        content_layout.addWidget(self.cards_scroll)
        page = PageLayoutWidget(
            tr("Select command")
            if self.select_command
            else tr("Manage commands")
            if self._command_mode
            else tr("Manage variables"),
            tr("Reusable shell commands available to scripts.")
            if self._command_mode
            else tr("Variables shared across this Snappy profile's scripts."),
            content,
            self,
            header_actions=self.count_badge,
        )
        self.viewLayout.insertWidget(0, page)
        self.search.textChanged.connect(self._filter_cards)

        if not self._close_only:
            if self.select_command:
                self.yesButton.setText(tr("Select command"))
            self._refresh()
            return

        self.buttonGroup.setFixedHeight(72)
        self.buttonLayout.setContentsMargins(24, 18, 24, 18)
        self.yesButton.hide()
        self.cancelButton.hide()
        self.buttonLayout.addStretch(1)
        self.close_button = PushButton(tr("Close"), self.buttonGroup)
        self.close_button.clicked.connect(self._close_manager)
        self.buttonLayout.addWidget(self.close_button)
        self.close_button.setFocus()
        self._refresh()

    def _close_manager(self):
        if self.validate():
            super().accept()

    def reject(self):
        """Treat Escape and window close as the single Close action where applicable."""
        if self._close_only:
            self._close_manager()
            return
        super().reject()

    def closeEvent(self, event):
        if self._close_only:
            event.ignore()
            self._close_manager()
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
        if self._card_mode:
            self._refresh_cards()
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

    def _refresh_cards(self):
        """Update the total count and show the definitions matching the search."""
        resources = self._resources()
        self.keys = sorted(
            (key for key in resources if key.kind is self.kind),
            key=lambda key: self._resource_name(resources[key]).casefold(),
        )
        self.count_badge.setText(self._count_text(len(self.keys)))
        if self.select_command:
            command_choices = self._command_choices
            assert command_choices is not None
            available_ids = {resources[key].id for key in self.keys}
            if self.selected_command_id not in available_ids:
                self.selected_command_id = None
            self.yesButton.setEnabled(self.selected_command_id is not None)
            for button in command_choices.buttons():
                command_choices.removeButton(button)
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item is not None and (widget := item.widget()) is not None:
                widget.hide()
                widget.deleteLater()

        query = self.search.text().strip().casefold()
        for key in self.keys:
            resource = resources[key]
            fields = (self._resource_name(resource), resource.description)
            if isinstance(resource, d.Command):
                fields += (resource.text, resource.shell, resource.executable)
            if not any(query in field.casefold() for field in fields):
                continue
            card = (
                self._command_card(key, resource)
                if isinstance(resource, d.Command)
                else self._variable_card(key, resource)
            )
            self.cards_layout.addWidget(card)

        if not self.cards_layout.count():
            if self._command_mode:
                message = (
                    tr("No commands match your search.")
                    if self.keys
                    else tr("No commands defined yet.")
                )
            else:
                message = (
                    tr("No variables match your search.")
                    if self.keys
                    else tr("No variables defined yet.")
                )
            empty = CaptionLabel(message, self.cards_host)
            empty.setContentsMargins(12, 14, 12, 14)
            self.cards_layout.addWidget(empty)

    def _count_text(self, count: int) -> str:
        if self._command_mode:
            return tr("1 command") if count == 1 else tr("{count} commands", count=count)
        return tr("{count} variables", count=count)

    @staticmethod
    def _resource_name(resource):
        return resource.key if isinstance(resource, d.Variable) else resource.name

    def _command_card(self, key, command: d.Command) -> QWidget:
        card = SimpleCardWidget(self.cards_host)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(14, 8, 12, 8)
        layout.setSpacing(14)

        details = QVBoxLayout()
        details.setSpacing(3)
        title = StrongBodyLabel(command.name, card)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        details.addWidget(title)
        if command.description:
            description = CaptionLabel(command.description, card)
            description.setTextFormat(Qt.TextFormat.PlainText)
            description.setWordWrap(True)
            details.addWidget(description)

        preview_text = " ".join(command.text.split())
        if len(preview_text) > 85:
            preview_text = preview_text[:84] + "…"
        preview = CaptionLabel(preview_text, card)
        preview.setTextFormat(Qt.TextFormat.PlainText)
        preview.setWordWrap(True)
        details.addWidget(preview)
        layout.addLayout(details, 1)
        shell_badge = InfoBadge.info(command.shell, card)
        shell_badge.setToolTip(command.executable)
        layout.addWidget(shell_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        if self.select_command:
            command_choices = self._command_choices
            assert command_choices is not None
            selector = RadioButton(card)
            selector.setAccessibleName(command.name)
            command_choices.addButton(selector)
            selector.setChecked(self.selected_command_id == command.id)
            selector.toggled.connect(
                lambda checked: self._select_command(command.id) if checked else None
            )
            card.clicked.connect(lambda: selector.setChecked(True))
            layout.addWidget(selector, 0, Qt.AlignmentFlag.AlignVCenter)
        self._add_card_actions(layout, card, key)
        return card

    def _select_command(self, command_id):
        self.selected_command_id = command_id
        self.yesButton.setEnabled(True)

    def _variable_card(self, key, variable: d.Variable) -> QWidget:
        """Build one compact card with its value and direct edit actions."""
        card = SimpleCardWidget(self.cards_host)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card.setMinimumHeight(62)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(14, 6, 12, 6)
        layout.setSpacing(14)

        definition = QWidget(card)
        definition_layout = QVBoxLayout(definition)
        definition_layout.setContentsMargins(0, 0, 0, 0)
        definition_layout.setSpacing(2)
        value = tr("Variable value is not set") if variable.value is None else str(variable.value)
        key_label = StrongBodyLabel("", definition)
        key_label.setTextFormat(Qt.TextFormat.RichText)
        key_label.setWordWrap(True)
        key_label.setText(
            f"{escape(variable.key)} → "
            f'<span style="color: {themeColor().name()}; font-weight: normal">'
            f"{escape(value)}</span>"
        )
        description_label = CaptionLabel(variable.description, definition)
        description_label.setTextFormat(Qt.TextFormat.PlainText)
        description_label.setWordWrap(True)
        description_label.setVisible(bool(variable.description))
        definition_layout.addWidget(key_label)
        definition_layout.addWidget(description_label)
        layout.addWidget(definition, 1)

        type_name = {
            d.VariableType.STRING: tr("String"),
            d.VariableType.NUMBER: tr("Number"),
            d.VariableType.PATH: tr("Path"),
        }[variable.type]
        type_badge = InfoBadge.info(type_name, card)
        layout.addWidget(type_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        self._add_card_actions(layout, card, key)
        return card

    def _add_card_actions(self, layout: QHBoxLayout, card: QWidget, key):
        edit_button = TransparentToolButton(FluentIcon.EDIT, card)
        edit_button.setFixedSize(32, 32)
        edit_button.setAccessibleName(tr("Edit"))
        edit_button.setToolTip(tr("Edit"))
        edit_button.clicked.connect(lambda checked=False, identity=key: self._edit_key(identity))
        layout.addWidget(edit_button)

        options_button = TransparentToolButton(FluentIcon.MORE, card)
        options_button.setFixedSize(32, 32)
        options_label = tr("Command options") if self._command_mode else tr("Variable options")
        options_button.setAccessibleName(options_label)
        options_button.setToolTip(options_label)
        options_menu = RoundMenu(parent=card)
        info_action = Action(FluentIcon.INFO, tr("Info"), options_menu)
        info_action.triggered.connect(lambda checked=False, identity=key: self._info_key(identity))
        export_action = Action(FluentIcon.IMAGE_EXPORT, tr("Export"), options_menu)
        export_action.setEnabled(self._can_export(key))
        if not export_action.isEnabled():
            export_action.setToolTip(tr("Save changes before exporting."))
        export_action.triggered.connect(
            lambda checked=False, identity=key: self._export_key(identity)
        )
        remove_action = Action(FluentIcon.DELETE, tr("Remove"), options_menu)
        remove_action.triggered.connect(
            lambda checked=False, identity=key: self._remove_key(identity)
        )
        if not self._command_mode:
            options_menu.addAction(info_action)
        if not self._command_mode or (self.save_on_accept and not self.shareable):
            options_menu.addAction(export_action)
            options_menu.addSeparator()
        options_menu.addAction(remove_action)
        options_button.clicked.connect(
            lambda checked=False, menu=options_menu, button=options_button: menu.exec(
                button.mapToGlobal(QPoint(0, button.height()))
            )
        )
        layout.addWidget(options_button)

    def _filter_cards(self, _text):
        self._refresh_cards()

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

    def apply_change(self, previous_changes, previous_removals):
        """Publish a profile edit or keep it in the enclosing editor draft."""
        if self.publish_immediately:
            if not self.validate():
                self.draft.changes = previous_changes
                self.draft.removals = previous_removals
                self.import_checks.clear()
                return
            self.import_checks.clear()
            self.published.emit()
        self._refresh()

    def _remove_key(self, key):
        previous_changes = dict(self.draft.changes)
        previous_removals = dict(self.draft.removals)
        try:
            self.draft.remove(key)
        except DefinitionInUse as error:
            self.show_error(tr("Used by: ") + ", ".join(error.dependents))
            return
        self.show_error("")
        self.apply_change(previous_changes, previous_removals)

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
            self.apply_change(previous_changes, previous_removals)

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
        if self.select_command:
            return self.selected_command_id is not None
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
                self.show_error(
                    describe_script_error(failure, resources=self._resources().values())
                )
                return False
        except (ValueError, OSError, RuntimeError, RevisionConflict, SnapshotConflict) as failure:
            self.show_error(describe_script_error(failure, resources=self._resources().values()))
            return False
        self.show_error("")
        return True

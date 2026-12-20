"""Create and edit scripts in the approved two-tab Fluent workspace."""

from datetime import datetime, timezone

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    CaptionLabel,
    CheckBox,
    DropDownPushButton,
    FluentIcon,
    IconWidget,
    InfoBadge,
    LineEdit,
    PrimaryPushButton,
    PushButton,
    RoundMenu,
    SegmentedWidget,
    SimpleCardWidget,
    SingleDirectionScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
    SwitchButton,
    TextEdit,
    TransparentToolButton,
)

from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import AutomationChoiceRequired
from snappy.model.script_management.definition_store import (
    DefinitionKind,
    RevisionConflict,
    SnapshotConflict,
)
from snappy.model.script_management.script_editing import ScriptEditingSession
from snappy.view.common.dialogs import (
    apply_fluent_dialog_theme,
    choose_three,
    show_message,
)
from snappy.view.definition_manager import DefinitionManagerDialog
from snappy.view.script_action_wizard import (
    ScriptActionWizard,
    action_icon,
    action_summary,
)
from snappy.view.script_node_editor import ScriptNodeEditor
from snappy.view.script_trigger_wizard import ScriptTriggerWizard


class ScriptNodeCard(SimpleCardWidget):
    """Clickable script node card with a Fluent accent outline when selected."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(72)
        self.setMaximumHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setBorderRadius(6)
        self._selected = False

    def set_selected(self, selected: bool):
        self._selected = selected
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._selected:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(AppColor.ACCENT.color(), 2))
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)


class ScriptEditor(QDialog):
    """Edit one script through Information and Nodes pages in a private draft."""

    saved = Signal()

    def __init__(self, parent: QWidget, session: ScriptEditingSession, *, shareable=False):
        super().__init__(parent)
        apply_fluent_dialog_theme(self)
        self.session = session
        self.shareable = shareable
        self._selected_node_id: str | None = None
        self.resize(1320, 760)
        self.setMinimumSize(980, 650)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(12)

        self.title_label = SubtitleLabel(self)
        layout.addWidget(self.title_label)
        self.subtitle = CaptionLabel(
            tr("Configure starts, then define what the script does in order."), self
        )
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.subtitle)

        self.tabs = SegmentedWidget(self)
        self.pages = QStackedWidget(self)
        layout.addWidget(self.tabs)
        layout.addWidget(self.pages, 1)
        self._build_information_page()
        self._build_nodes_page()
        self.pages.addWidget(self.information_page)
        self.tabs.addItem("information", tr("Information"))
        self.pages.addWidget(self.nodes_page)
        self.tabs.addItem("nodes", tr("Nodes"))
        self.tabs.currentItemChanged.connect(self._select_page)
        self.tabs.setCurrentItem("information")

        footer = QHBoxLayout()
        footer.setSpacing(10)
        footer.addStretch(1)
        self.cancel_button = PushButton(tr("Cancel"), self)
        self.save_button = PrimaryPushButton(self)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.save_button)
        layout.addLayout(footer)
        self.cancel_button.clicked.connect(self.close)
        self.save_button.clicked.connect(self.save)

        self.name.textChanged.connect(self._fields_changed)
        self.description.textChanged.connect(self._fields_changed)
        self.notes.textChanged.connect(self._fields_changed)
        self.working_directory.textChanged.connect(self._fields_changed)
        self.stop_on_error.toggled.connect(self._fields_changed)
        self.automatic.checkedChanged.connect(self._automatic_toggled)
        self._refresh()

    def _build_information_page(self):
        self.information_page = QWidget(self.pages)
        layout = QVBoxLayout(self.information_page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        identity = SimpleCardWidget(self.information_page)
        identity_layout = QHBoxLayout(identity)
        identity_layout.setContentsMargins(14, 12, 14, 12)
        identity_layout.setSpacing(12)
        self.name = LineEdit(identity)
        self.name.setText(self.session.script.name)
        self.description = LineEdit(identity)
        self.description.setText(self.session.script.description)
        name_group = self._field_group(identity, tr("Script name"), self.name, required=True)
        description_group = self._field_group(
            identity, tr("Description (optional)"), self.description
        )
        identity_layout.addWidget(name_group, 1)
        identity_layout.addWidget(description_group, 2)
        layout.addWidget(identity)

        notes_card = SimpleCardWidget(self.information_page)
        notes_layout = QVBoxLayout(notes_card)
        notes_layout.setContentsMargins(14, 12, 14, 12)
        notes_layout.setSpacing(6)
        notes_layout.addWidget(StrongBodyLabel(tr("Notes (optional)"), notes_card))
        self.notes = TextEdit(notes_card)
        self.notes.setPlainText(session_value(self.session.script.notes))
        self.notes.setFixedHeight(68)
        notes_layout.addWidget(self.notes)
        layout.addWidget(notes_card)

        directory_card = SimpleCardWidget(self.information_page)
        directory_layout = QVBoxLayout(directory_card)
        directory_layout.setContentsMargins(14, 12, 14, 12)
        directory_layout.setSpacing(6)
        directory_layout.addWidget(StrongBodyLabel(tr("Working directory"), directory_card))
        directory_row = QHBoxLayout()
        directory_row.setContentsMargins(0, 0, 0, 0)
        directory_row.setSpacing(8)
        self.working_directory = LineEdit(directory_card)
        self.working_directory.setText(self.session.script.working_directory)
        self.working_directory.setPlaceholderText(tr("Automatic working directory"))
        directory_row.addWidget(self.working_directory, 1)
        self.choose_directory = PushButton(tr("Choose folder"), directory_card, FluentIcon.FOLDER)
        self.choose_directory.clicked.connect(self._choose_working_directory)
        directory_row.addWidget(self.choose_directory)
        directory_layout.addLayout(directory_row)
        help_text = CaptionLabel(
            tr("If left blank, Snappy creates a separate working folder for each run."),
            directory_card,
        )
        help_text.setWordWrap(True)
        directory_layout.addWidget(help_text)
        layout.addWidget(directory_card)

        policies = QWidget(self.information_page)
        policies_layout = QHBoxLayout(policies)
        policies_layout.setContentsMargins(0, 0, 0, 0)
        policies_layout.setSpacing(12)

        stop_card = SimpleCardWidget(policies)
        stop_layout = QHBoxLayout(stop_card)
        stop_layout.setContentsMargins(14, 12, 14, 12)
        stop_layout.setSpacing(12)
        self.stop_on_error = CheckBox("", stop_card)
        self.stop_on_error.setChecked(self.session.script.stop_on_error)
        stop_layout.addWidget(self.stop_on_error, 0, Qt.AlignmentFlag.AlignVCenter)
        stop_copy = self._text_group(
            stop_card,
            tr("Stop after the first error"),
            tr("Skip later actions when one action fails."),
        )
        stop_layout.addWidget(stop_copy, 1)
        policies_layout.addWidget(stop_card, 1)

        automatic_card = SimpleCardWidget(policies)
        automatic_layout = QHBoxLayout(automatic_card)
        automatic_layout.setContentsMargins(14, 12, 14, 12)
        automatic_layout.setSpacing(12)
        automatic_copy = self._text_group(
            automatic_card,
            tr("Automatic starts"),
            tr("Allow automatic triggers to start this script."),
        )
        automatic_layout.addWidget(automatic_copy, 1)
        self.automatic = SwitchButton(automatic_card)
        self.automatic.setChecked(self.session.script.automatic_enabled)
        self._update_automatic_label(self.session.script.automatic_enabled)
        automatic_layout.addWidget(self.automatic, 0, Qt.AlignmentFlag.AlignVCenter)
        policies_layout.addWidget(automatic_card, 1)
        layout.addWidget(policies)
        layout.addStretch(1)

    @staticmethod
    def _field_group(parent: QWidget, title: str, field: QWidget, *, required=False):
        group = QWidget(parent)
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        label = StrongBodyLabel(title + (" *" if required else ""), group)
        layout.addWidget(label)
        layout.addWidget(field)
        return group

    @staticmethod
    def _text_group(parent: QWidget, title: str, description: str):
        group = QWidget(parent)
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        layout.addWidget(StrongBodyLabel(title, group))
        label = CaptionLabel(description, group)
        label.setWordWrap(True)
        layout.addWidget(label)
        return group

    def _build_nodes_page(self):
        self.nodes_page = QWidget(self.pages)
        layout = QVBoxLayout(self.nodes_page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(8)
        self.add_trigger = DropDownPushButton(tr("Add trigger"), self.nodes_page, FluentIcon.ADD)
        self.trigger_menu = RoundMenu(parent=self.add_trigger)
        self.manual_trigger_action = Action(FluentIcon.PLAY, tr("Manual"), self.trigger_menu)
        self.automatic_trigger_action = Action(
            FluentIcon.HISTORY, tr("Automatic"), self.trigger_menu
        )
        self.trigger_menu.addActions([self.manual_trigger_action, self.automatic_trigger_action])
        self.add_trigger.setMenu(self.trigger_menu)
        self.manual_trigger_action.triggered.connect(
            lambda _checked=False: self._add_manual_trigger()
        )
        self.automatic_trigger_action.triggered.connect(
            lambda _checked=False: self._add_automatic_trigger()
        )
        toolbar.addWidget(self.add_trigger)

        self.add_action = PushButton(tr("Add action"), self.nodes_page, FluentIcon.ADD)
        self.add_action.clicked.connect(self._add_action)
        toolbar.addWidget(self.add_action)
        toolbar.addStretch(1)
        self.variables = PushButton(tr("Manage variables"), self.nodes_page, FluentIcon.TAG)
        self.commands = PushButton(
            tr("Manage commands"), self.nodes_page, FluentIcon.COMMAND_PROMPT
        )
        toolbar.addWidget(self.variables)
        toolbar.addWidget(self.commands)
        layout.addLayout(toolbar)

        panels = QWidget(self.nodes_page)
        panels_layout = QHBoxLayout(panels)
        panels_layout.setContentsMargins(0, 0, 0, 0)
        panels_layout.setSpacing(14)
        (
            self.trigger_panel,
            self.trigger_count,
            self.trigger_cards_layout,
            self.trigger_cards_host,
        ) = self._create_node_panel(tr("Triggers"), panels)
        (
            self.action_panel,
            self.action_count,
            self.action_cards_layout,
            self.action_cards_host,
        ) = self._create_node_panel(tr("Actions · execution sequence"), panels)
        panels_layout.addWidget(self.trigger_panel, 1)
        panels_layout.addWidget(self.action_panel, 1)
        layout.addWidget(panels, 1)

        self.nodes_note = CaptionLabel(self.nodes_page)
        self.nodes_note.setWordWrap(True)
        layout.addWidget(self.nodes_note)
        self.variables.clicked.connect(lambda: self._manage(DefinitionKind.VARIABLE))
        self.commands.clicked.connect(lambda: self._manage(DefinitionKind.COMMAND))

    def _create_node_panel(self, title: str, parent: QWidget):
        panel = SimpleCardWidget(parent)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(14, 12, 14, 12)
        panel_layout.setSpacing(10)

        header = QHBoxLayout()
        header.addWidget(StrongBodyLabel(title, panel), 1)
        count = InfoBadge.info("0", panel)
        header.addWidget(count, 0, Qt.AlignmentFlag.AlignVCenter)
        panel_layout.addLayout(header)

        scroll = SingleDirectionScrollArea(panel)
        scroll.setWidgetResizable(True)
        scroll.enableTransparentBackground()
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget(scroll)
        host.setObjectName("scriptNodeCards")
        host.setStyleSheet("QWidget#scriptNodeCards { background: transparent; }")
        cards_layout = QVBoxLayout(host)
        cards_layout.setContentsMargins(1, 1, 1, 1)
        cards_layout.setSpacing(8)
        cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(host)
        panel_layout.addWidget(scroll, 1)
        return panel, count, cards_layout, host

    def _choose_working_directory(self):
        """Choose an existing working directory; cancelling leaves the draft unchanged."""
        path = QFileDialog.getExistingDirectory(
            self, tr("Working directory"), self.working_directory.text()
        )
        if path:
            self.working_directory.setText(path)

    def _select_page(self, route_key: str):
        page = self.information_page if route_key == "information" else self.nodes_page
        self.pages.setCurrentWidget(page)

    def _fields_changed(self, *_):
        self.session.update(
            name=self.name.text().strip(),
            description=self.description.text(),
            notes=self.notes.toPlainText(),
            working_directory=self.working_directory.text().strip(),
            stop_on_error=self.stop_on_error.isChecked(),
            automatic_enabled=self.automatic.isChecked(),
        )
        self._title()

    def _automatic_toggled(self, checked):
        self._update_automatic_label(checked)
        self._fields_changed()

    def _update_automatic_label(self, checked):
        self.automatic.label.setText(tr("On") if checked else tr("Off"))

    def _title(self):
        title = tr("Create script") if self.session.is_new else tr("Edit script")
        self.title_label.setText(title)
        self.setWindowTitle(title + (" *" if self.session.dirty else ""))
        self.save_button.setText(tr("Create script") if self.session.is_new else tr("Save script"))

    @property
    def selected_node_index(self) -> int:
        """Return the selected node's current index, or ``-1`` when none is selected."""
        return next(
            (
                index
                for index, node in enumerate(self.session.script.nodes)
                if node.id == self._selected_node_id
            ),
            -1,
        )

    def _refresh(self, selection=None):
        nodes = self.session.script.nodes
        if isinstance(selection, int):
            selection = nodes[selection].id if 0 <= selection < len(nodes) else None
        if selection is not None:
            self._selected_node_id = selection
        if not any(node.id == self._selected_node_id for node in nodes):
            self._selected_node_id = None

        triggers = tuple(node for node in nodes if isinstance(node, d.Trigger))
        actions = tuple(node for node in nodes if isinstance(node, d.Action))
        self.trigger_count.setText(str(len(triggers)))
        self.action_count.setText(str(len(actions)))
        self._clear_cards(self.trigger_cards_layout)
        self._clear_cards(self.action_cards_layout)
        commands = {command.id: command for command in self._commands()}

        if not triggers:
            self.trigger_cards_layout.addWidget(
                CaptionLabel(
                    tr("Add a manual or automatic trigger to start the script."),
                    self.trigger_cards_host,
                )
            )
        for node in triggers:
            self.trigger_cards_layout.addWidget(
                self._node_card(node, len(triggers), action_index=None, commands=commands)
            )

        if not actions:
            self.action_cards_layout.addWidget(
                CaptionLabel(
                    tr("Add actions with the guided action wizard."), self.action_cards_host
                )
            )
        for index, node in enumerate(actions):
            self.action_cards_layout.addWidget(
                self._node_card(node, len(actions), action_index=index, commands=commands)
            )

        self.nodes_note.setText(
            tr(
                "{count} triggers · {actions} actions · "
                "Actions are added only after the wizard is complete.",
                count=len(triggers),
                actions=len(actions),
            )
        )
        self.manual_trigger_action.setEnabled(
            not any(isinstance(node, d.ManualTrigger) for node in nodes)
        )
        self._title()

    @staticmethod
    def _clear_cards(layout):
        while layout.count():
            item = layout.takeAt(0)
            if widget := item.widget():
                widget.deleteLater()

    def _node_card(self, node: d.Node, action_count: int, *, action_index, commands):
        card = ScriptNodeCard(
            self.trigger_cards_host if isinstance(node, d.Trigger) else self.action_cards_host
        )
        card.set_selected(node.id == self._selected_node_id)
        card.clicked.connect(lambda identity=node.id: self._select_node(identity))
        layout = QHBoxLayout(card)
        layout.setContentsMargins(12, 9, 10, 9)
        layout.setSpacing(10)

        icon = self._node_icon(node)
        glyph = IconWidget(icon, card)
        glyph.setFixedSize(20, 20)
        layout.addWidget(glyph, 0, Qt.AlignmentFlag.AlignVCenter)

        identity = QWidget(card)
        identity_layout = QVBoxLayout(identity)
        identity_layout.setContentsMargins(0, 0, 0, 0)
        identity_layout.setSpacing(3)
        name = StrongBodyLabel(node.name, identity)
        name.setTextFormat(Qt.TextFormat.PlainText)
        summary = self._node_summary(node, commands)
        detail = CaptionLabel(summary, identity)
        detail.setTextFormat(Qt.TextFormat.PlainText)
        detail.setWordWrap(True)
        identity_layout.addWidget(name)
        identity_layout.addWidget(detail)
        layout.addWidget(identity, 1)

        if isinstance(node, d.ManualTrigger):
            layout.addWidget(InfoBadge.info(tr("Manual"), card), 0, Qt.AlignmentFlag.AlignVCenter)
        elif isinstance(node, d.AutomaticTrigger):
            layout.addWidget(
                InfoBadge.info(tr("Automatic"), card), 0, Qt.AlignmentFlag.AlignVCenter
            )
        else:
            layout.addWidget(
                InfoBadge.info(str((action_index or 0) + 1), card),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )

        edit_button = TransparentToolButton(FluentIcon.EDIT, card)
        edit_button.setFixedSize(30, 30)
        edit_button.setAccessibleName(tr("Edit"))
        edit_button.setToolTip(tr("Edit"))
        edit_button.clicked.connect(
            lambda _checked=False, identity=node.id: self._edit_node(identity)
        )
        layout.addWidget(edit_button)

        options_button = TransparentToolButton(FluentIcon.MORE, card)
        options_button.setFixedSize(30, 30)
        options_button.setAccessibleName(tr("Node options"))
        options_button.setToolTip(tr("Node options"))
        menu = RoundMenu(parent=card)
        edit_action = Action(FluentIcon.EDIT, tr("Edit"), menu)
        edit_action.triggered.connect(
            lambda _checked=False, identity=node.id: self._edit_node(identity)
        )
        menu.addAction(edit_action)
        if isinstance(node, d.Action):
            move_up = Action(FluentIcon.UP, tr("Move up"), menu)
            move_up.setEnabled(action_index > 0)
            move_up.triggered.connect(
                lambda _checked=False, identity=node.id: self._move_action(identity, -1)
            )
            menu.addAction(move_up)
            move_down = Action(FluentIcon.DOWN, tr("Move down"), menu)
            move_down.setEnabled(action_index + 1 < action_count)
            move_down.triggered.connect(
                lambda _checked=False, identity=node.id: self._move_action(identity, 1)
            )
            menu.addAction(move_down)
        menu.addSeparator()
        remove_action = Action(FluentIcon.DELETE, tr("Remove"), menu)
        remove_action.triggered.connect(
            lambda _checked=False, identity=node.id: self._remove_node(identity)
        )
        menu.addAction(remove_action)
        options_button.clicked.connect(
            lambda _checked=False, current_menu=menu, button=options_button: current_menu.exec(
                button.mapToGlobal(QPoint(0, button.height()))
            )
        )
        layout.addWidget(options_button)
        return card

    @staticmethod
    def _node_icon(node: d.Node):
        if isinstance(node, d.ManualTrigger):
            return FluentIcon.PLAY
        if isinstance(node, d.AutomaticTrigger):
            return FluentIcon.HISTORY
        if isinstance(node, d.Action):
            return action_icon(node)
        return FluentIcon.INFO

    @staticmethod
    def _node_summary(node: d.Node, commands: dict[str, d.Command]) -> str:
        if node.description.strip():
            return node.description.strip()
        if isinstance(node, d.ManualTrigger):
            return tr("Start it from the Scripts page.")
        if isinstance(node, d.AutomaticTrigger):
            parts = [ScriptTriggerWizard._event_label(node.event)]
            parts.append(
                tr("All catalogues")
                if node.catalogue_scope is d.CatalogueScope.ALL
                else node.catalogue_id
            )
            if node.snapshot_ids:
                parts.append(tr("{count} snapshots selected", count=len(node.snapshot_ids)))
            elif node.snapshot_tags:
                parts.append(tr("Tags: {tags}", tags=", ".join(node.snapshot_tags)))
            return "  ·  ".join(part for part in parts if part)
        if isinstance(node, d.Action):
            return action_summary(node, commands)
        return ""

    def _select_node(self, node_id: str):
        self._selected_node_id = node_id
        self._refresh(node_id)

    def _commands(self):
        resources = {
            key: item.definition for key, item in self.session.draft.base.definitions.items()
        }
        resources.update(self.session.draft.changes)
        for key in self.session.draft.removals:
            resources.pop(key, None)
        return tuple(item for item in resources.values() if isinstance(item, d.Command))

    def _catalogues(self):
        environment = self.session.draft.store.environment
        return environment.catalogues if environment is not None else {}

    def _add_manual_trigger(self):
        """Collect the required metadata for the script's one manual start."""
        if any(isinstance(node, d.ManualTrigger) for node in self.session.script.nodes):
            return
        dialog = ScriptNodeEditor(
            self,
            node=None,
            catalogues=self._catalogues(),
            allowed_types=(d.ManualTrigger,),
        )
        if dialog.exec():
            node = dialog.get_node()
            self.session.put_node(node)
            self._refresh(node.id)

    def _add_automatic_trigger(self):
        """Open the four-step event, catalogue, filter, and activation wizard."""
        dialog = ScriptTriggerWizard(
            self,
            self._catalogues(),
            automatic_enabled=self.session.script.automatic_enabled,
        )
        if dialog.exec() and dialog.result_trigger is not None:
            self.session.put_node(dialog.result_trigger)
            self.automatic.setChecked(dialog.automatic_enabled)
            self.session.update(automatic_enabled=dialog.automatic_enabled)
            self._refresh(dialog.result_trigger.id)

    def _add_action(self):
        """Open the approved type, configure, and review action wizard."""
        dialog = ScriptActionWizard(self, self._commands(), catalogues=self._catalogues())
        if dialog.exec() and dialog.result_action is not None:
            self.session.put_node(dialog.result_action)
            self._refresh(dialog.result_action.id)

    def _edit_node(self, node_id: str):
        node = next((item for item in self.session.script.nodes if item.id == node_id), None)
        if node is None:
            return
        if isinstance(node, d.AutomaticTrigger):
            dialog = ScriptTriggerWizard(
                self,
                self._catalogues(),
                node,
                automatic_enabled=self.session.script.automatic_enabled,
            )
            if dialog.exec() and dialog.result_trigger is not None:
                self.session.put_node(dialog.result_trigger)
                self.automatic.setChecked(dialog.automatic_enabled)
                self.session.update(automatic_enabled=dialog.automatic_enabled)
                self._refresh(node.id)
            return
        dialog = ScriptNodeEditor(
            self,
            self._commands(),
            node,
            catalogues=self._catalogues(),
            allowed_types=(type(node),),
        )
        if dialog.exec():
            updated = dialog.get_node()
            self.session.put_node(updated)
            self._refresh(updated.id)

    def _remove_node(self, node_id: str):
        try:
            self.session.remove_node(node_id)
        except KeyError:
            return
        self._selected_node_id = None
        self._refresh()

    def _move_action(self, node_id: str, offset: int):
        nodes = list(self.session.script.nodes)
        action_positions = [index for index, node in enumerate(nodes) if isinstance(node, d.Action)]
        current_position = next(
            (
                position
                for position, index in enumerate(action_positions)
                if nodes[index].id == node_id
            ),
            None,
        )
        if current_position is None:
            return
        target_position = current_position + offset
        if not 0 <= target_position < len(action_positions):
            return
        left, right = action_positions[current_position], action_positions[target_position]
        nodes[left], nodes[right] = nodes[right], nodes[left]
        self.session.update(nodes=tuple(nodes))
        self._refresh(node_id)

    def _manage(self, kind):
        DefinitionManagerDialog(
            self, self.session.draft, kind, save_on_accept=False, shareable=self.shareable
        ).exec()
        self._title()

    def save(self) -> bool:
        """Save all draft changes, reporting errors without closing the editor."""
        if not self.session.dirty:
            return True
        self.session.update(modified_at=datetime.now(timezone.utc))
        try:
            self.session.save()
        except AutomationChoiceRequired as error:
            choice = choose_three(
                self,
                tr("Affected scripts"),
                tr("Disable automatic starts for: ") + ", ".join(error.script_ids),
                tr("Yes"),
                tr("No"),
            )
            if choice == 0:
                return False
            try:
                self.session.save(disable_automations=choice == 1)
            except (
                ValueError,
                OSError,
                RuntimeError,
                RevisionConflict,
                SnapshotConflict,
            ) as failure:
                show_message(self, tr("Save script"), str(failure))
                return False
        except (ValueError, OSError, RuntimeError, RevisionConflict, SnapshotConflict) as error:
            show_message(self, tr("Save script"), str(error))
            return False
        self._title()
        self.saved.emit()
        return True

    def closeEvent(self, event):
        if self.session.dirty:
            choice = choose_three(
                self,
                tr("Unsaved changes"),
                tr("Save changes before closing?"),
                tr("Save"),
                tr("Discard"),
            )
            if choice == 0:
                event.ignore()
                return
            if choice == 1 and not self.save():
                event.ignore()
                return
        event.accept()
        self.done(QDialog.DialogCode.Rejected)

    def reject(self):
        self.close()


def session_value(value):
    """Keep optional text controls initialized with a predictable string."""
    return value or ""

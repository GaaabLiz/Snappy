"""Script list and history views."""

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from pylizlib.core.os.snap import Snapshot
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    CaptionLabel,
    CommandBar,
    FluentIcon,
    SubtitleLabel,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import ScriptConfiguration, Variable
from snappy.view.common.frame import SnappyQFrame
from snappy.view.common.metrics import MetricsPanel
from snappy.view.scripts_script_card import ScriptCard
from snappy.view.scripts_variable_editor_dialog import VariableEditor
from snappy.view.scripts_variables_dialog import VariablesDialog


class ScriptsPage(SnappyQFrame):
    shown = Signal()
    run_requested = Signal(str)
    stop_requested = Signal(str)
    monitor_requested = Signal(str)
    enabled_requested = Signal(str, bool)
    edit_requested = Signal(str)
    remove_requested = Signal(str)
    latest_requested = Signal(str)
    export_requested = Signal(str)

    def __init__(self):
        super().__init__(tr("Scripts"), subtitle=tr("Manage local scripts, commands and triggers."))
        self.install_label_title()
        self.master_layout.setContentsMargins(26, 18, 26, 10)
        self.master_layout.setSpacing(12)
        self.metrics = MetricsPanel(
            [
                (tr("Total scripts"), "0"),
                (tr("Active automations"), "0"),
                (tr("Running"), "0"),
            ],
            self,
            values_on_top=True,
            separators=True,
            value_size=28,
        )
        self.master_layout.addWidget(self.metrics)
        bar_container = QWidget(self)
        bar_layout = QVBoxLayout(bar_container)
        bar_layout.setContentsMargins(0, 8, 0, 0)
        bar_layout.setSpacing(0)
        self.bar = CommandBar(bar_container)
        self.bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.create_action = Action(FluentIcon.ADD, tr("Create script"), self)
        self.variables = Action(FluentIcon.EDIT, tr("Manage variables"), self)
        self.commands = Action(FluentIcon.COMMAND_PROMPT, tr("Manage commands"), self)
        self.history = Action(FluentIcon.HISTORY, tr("Execution history"), self)
        self.import_action = Action(FluentIcon.DOWNLOAD, tr("Import script"), self)
        self.bar.addActions(
            [
                self.create_action,
                self.variables,
                self.commands,
                self.history,
                self.import_action,
            ]
        )
        bar_layout.addWidget(self.bar)
        self.master_layout.addWidget(bar_container)

        self.master_layout.addSpacing(10)
        self.install_scroll_on(self.master_layout)
        sections = self.get_scroll_layout()
        sections.setContentsMargins(0, 0, 12, 12)
        sections.setSpacing(20)
        sections.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.automatic = _ScriptSection(
            tr("Automatic scripts"), tr("No automatic scripts yet."), self
        )
        self.custom = _ScriptSection(tr("Manual scripts"), tr("No manual scripts yet."), self)
        sections.addWidget(self.automatic)
        sections.addWidget(self.custom)
        self.cards: dict[str, ScriptCard] = {}
        self._running = False
        self._active_script_id = None
        self._stoppable = False
        self._stopping = False
        self._active_run_count = 0

    def showEvent(self, e):
        super().showEvent(e)
        self.shown.emit()

    def update_scripts(
        self,
        config: ScriptConfiguration,
        catalogue_path: Path,
        snapshots: Sequence[Snapshot],
        latest_execution_dates: Mapping[str, str] | None = None,
    ):
        active_automations = sum(
            script.trigger is not None and script.enabled for script in config.scripts
        )
        self.metrics.set_values(
            (str(len(config.scripts)), str(active_automations), str(self._active_run_count))
        )
        expanded = {key for key, card in self.cards.items() if card.expand_button.isChecked()}
        self.automatic.clear()
        self.custom.clear()
        self.cards.clear()

        commands = {command.id: command.name for command in config.commands}
        by_id = {snapshot.id: snapshot for snapshot in snapshots}
        latest_execution_dates = latest_execution_dates or {}
        for script in config.scripts:
            section = self.automatic if script.trigger is not None else self.custom
            names = by_id if script.applies_to_catalogue(catalogue_path) else {}
            card = ScriptCard(
                script, commands, names, section, latest_execution_dates.get(script.id)
            )
            self.cards[script.id] = card
            card.run_requested.connect(self.run_requested)
            card.stop_requested.connect(self.stop_requested)
            card.monitor_requested.connect(self.monitor_requested)
            card.enabled_requested.connect(self.enabled_requested)
            card.edit_requested.connect(self.edit_requested)
            card.remove_requested.connect(self.remove_requested)
            card.latest_requested.connect(self.latest_requested)
            card.export_requested.connect(self.export_requested)
            card.expand_button.setChecked(script.id in expanded)
            self._update_card_state(card)
            section.add_card(card)

    def set_active_run_count(self, count: int):
        self._active_run_count = max(0, count)
        self.metrics.value_labels[2].setText(str(self._active_run_count))

    def manage_variables(
        self,
        variables: Sequence[Variable],
        validate: Callable[[tuple[Variable, ...]], None],
    ) -> tuple[Variable, ...] | None:
        """Show the variable editor and return the confirmed variable list."""

        def edit(parent: QWidget, item: Variable | None):
            dialog = VariableEditor(parent, item)
            return dialog.get_variable() if dialog.exec() else None

        dialog = VariablesDialog(self.window(), variables, edit, validate)
        return tuple(dialog.items) if dialog.exec() else None

    def set_running(
        self,
        running: bool,
        *,
        script_id: str | None = None,
        stoppable: bool = False,
        stopping: bool = False,
    ):
        self._running = running
        self._active_script_id = script_id if running else None
        self._stoppable = stoppable
        self._stopping = stopping
        for card in self.cards.values():
            self._update_card_state(card)

    def _update_card_state(self, card: ScriptCard):
        card.set_running(
            self._running,
            active=card.script.id == self._active_script_id,
            stoppable=self._stoppable,
            stopping=self._stopping,
        )


class _ScriptSection(QWidget):
    def __init__(self, title: str, empty_text: str, parent: QWidget):
        super().__init__(parent)
        self.layout_root = QVBoxLayout(self)
        self.layout_root.setContentsMargins(0, 0, 0, 0)
        self.layout_root.setSpacing(8)
        self.layout_root.addWidget(SubtitleLabel(title, self))
        self.empty = CaptionLabel(empty_text, self)
        self.layout_root.addWidget(self.empty)
        self.card_layout = QVBoxLayout()
        self.card_layout.setSpacing(8)
        self.layout_root.addLayout(self.card_layout)

    def clear(self):
        while (item := self.card_layout.takeAt(0)) is not None:
            if (card := item.widget()) is not None:
                card.hide()
                card.deleteLater()
        self.empty.show()

    def add_card(self, card: ScriptCard):
        self.empty.hide()
        self.card_layout.addWidget(card)

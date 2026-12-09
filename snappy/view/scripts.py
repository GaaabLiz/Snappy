"""Script list and history views."""

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from pylizlib.core.os.snap import Snapshot
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    CommandBar,
    FluentIcon,
    ScrollArea,
    SegmentedWidget,
)

from snappy.application.i18n import tr
from snappy.domain.scripts import ScriptConfiguration, Variable
from snappy.view.common.frame import SnappyQFrame
from snappy.view.common.section import SectionWidget
from snappy.view.scripts_card import ScriptCard
from snappy.view.scripts_variables import VariableEditor, VariablesDialog


class ScriptsPage(SnappyQFrame):
    shown = Signal()
    run_requested = Signal(str)
    stop_requested = Signal(str)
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
        bar_container = QWidget(self)
        bar_layout = QVBoxLayout(bar_container)
        bar_layout.setContentsMargins(0, 16, 0, 0)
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
        self.tabs = SegmentedWidget(self)
        self.pages = QStackedWidget(self)
        self.automatic = SectionWidget(
            tr("Automatic scripts"), self, empty_text=tr("No automatic scripts yet."), spacing=8
        )
        self.custom = SectionWidget(
            tr("Manual scripts"), self, empty_text=tr("No manual scripts yet."), spacing=8
        )
        self.automatic.heading.hide()
        self.custom.heading.hide()

        self.tabs.addItem(routeKey="automatic", text=tr("Automatic scripts"))
        self.tabs.addItem(routeKey="manual", text=tr("Manual scripts"))
        self.automatic_page = self._scroll_page(self.automatic)
        self.manual_page = self._scroll_page(self.custom)
        self.pages.addWidget(self.automatic_page)
        self.pages.addWidget(self.manual_page)
        self.tabs.currentItemChanged.connect(self._switch_script_tab)
        self.tabs.setCurrentItem("automatic")
        self.pages.setCurrentWidget(self.automatic_page)
        self.master_layout.addWidget(self.tabs)
        self.master_layout.addWidget(self.pages, 1)

        self.cards: dict[str, ScriptCard] = {}
        self._running = False
        self._active_script_id = None
        self._stoppable = False
        self._stopping = False

    def _scroll_page(self, section: SectionWidget) -> ScrollArea:
        area = ScrollArea(self.pages)
        area.setWidgetResizable(True)
        content = QWidget(area)
        content.setObjectName("scriptTabContent")
        content.setStyleSheet("#scriptTabContent { background: transparent; }")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 12, 12)
        layout.setSpacing(20)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(section)
        layout.addStretch(1)
        area.setWidget(content)
        area.enableTransparentBackground()
        return area

    def _switch_script_tab(self, route_key: str) -> None:
        page = self.automatic_page if route_key == "automatic" else self.manual_page
        self.pages.setCurrentWidget(page)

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
            card.enabled_requested.connect(self.enabled_requested)
            card.edit_requested.connect(self.edit_requested)
            card.remove_requested.connect(self.remove_requested)
            card.latest_requested.connect(self.latest_requested)
            card.export_requested.connect(self.export_requested)
            card.expand_button.setChecked(script.id in expanded)
            self._update_card_state(card)
            section.add_card(card)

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

"""One Fluent Scripts page containing the saved script cards and run history."""

from collections.abc import Mapping, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidgetItem, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    CaptionLabel,
    CommandBar,
    FluentIcon,
    ListWidget,
    PushButton,
    RoundMenu,
    TransparentDropDownPushButton,
)
from shiboken6 import isValid

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.view.common.dialogs import apply_fluent_dialog_theme
from snappy.view.common.frame import SnappyQFrame
from snappy.view.script_card import ScriptCard


class ScriptWorkspace(SnappyQFrame):
    """Present all saved scripts in one page and keep runs in a history dialog.

    This widget emits requests only. The controller performs persistence and
    execution work, then refreshes cards and run history from the v2 services.
    """

    create_requested = Signal()
    import_requested = Signal()
    template_requested = Signal()
    history_requested = Signal()
    edit_requested = Signal(str)
    export_requested = Signal(str)
    remove_requested = Signal(str)
    play_requested = Signal(str)
    stop_requested = Signal(str)
    dismiss_requested = Signal(str)
    detail_requested = Signal(str)
    enabled_requested = Signal(str, bool)
    variables_requested = Signal()
    commands_requested = Signal()
    repositories_requested = Signal()

    def __init__(self):
        super().__init__(tr("Scripts"), subtitle=tr("Manage local scripts, commands and triggers."))
        self.install_label_title()
        self.master_layout.setContentsMargins(26, 18, 26, 10)
        self.master_layout.setSpacing(12)
        self._setup_command_bar()

        self.install_scroll_on(self.master_layout)
        self.card_layout = self.get_scroll_layout()
        self.card_layout.setContentsMargins(0, 0, 12, 12)
        self.card_layout.setSpacing(8)
        self.card_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.empty_state = CaptionLabel(tr("No scripts yet."), self)
        self.empty_state.setWordWrap(True)
        self.card_layout.addWidget(self.empty_state)

        self.scripts: tuple[d.Script, ...] = ()
        self.commands: dict[str, str] = {}
        self.cards: dict[str, ScriptCard] = {}
        self.runs: tuple[object, ...] = ()
        self.active_ids: set[str] = set()
        self.active_phases: dict[str, str] = {}
        self.history_dialog: QDialog | None = None
        self.run_list: ListWidget | None = None
        self.stop: PushButton | None = None
        self.detail: PushButton | None = None
        self.dismiss: PushButton | None = None

    def _setup_command_bar(self) -> None:
        self.create_button = TransparentDropDownPushButton(
            tr("Create script"), self, FluentIcon.ADD
        )
        self.create_button.setFixedHeight(34)
        create_menu = RoundMenu(parent=self)
        create_custom = Action(FluentIcon.ADD, tr("Custom script"), self)
        create_template = Action(FluentIcon.FOLDER, tr("From repository"), self)
        create_custom.triggered.connect(lambda: self.create_requested.emit())
        create_template.triggered.connect(lambda: self.template_requested.emit())
        create_menu.addActions([create_custom, create_template])
        self.create_button.setMenu(create_menu)

        self.import_action = Action(
            FluentIcon.DOWNLOAD,
            tr("Import script"),
            triggered=lambda: self.import_requested.emit(),
        )
        self.variables_action = Action(
            FluentIcon.EDIT,
            tr("Manage variables"),
            triggered=lambda: self.variables_requested.emit(),
        )
        self.commands_action = Action(
            FluentIcon.COMMAND_PROMPT,
            tr("Manage commands"),
            triggered=lambda: self.commands_requested.emit(),
        )
        self.repositories_action = Action(
            FluentIcon.FOLDER,
            tr("Manage repositories"),
            triggered=lambda: self.repositories_requested.emit(),
        )
        self.history_action = Action(
            FluentIcon.HISTORY,
            tr("Execution history"),
            triggered=lambda: self.history_requested.emit(),
        )

        bar_container = QWidget(self)
        bar_layout = QVBoxLayout(bar_container)
        bar_layout.setContentsMargins(0, 16, 0, 0)
        bar_layout.setSpacing(0)
        self.bar = CommandBar(bar_container)
        self.bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.bar.addWidget(self.create_button)
        self.bar.addAction(self.import_action)
        self.bar.addSeparator()
        self.bar.addActions([self.variables_action, self.commands_action, self.repositories_action])
        self.bar.addSeparator()
        self.bar.addAction(self.history_action)
        self.bar.setMinimumWidth(self.bar.suitableWidth())
        bar_layout.addWidget(self.bar)
        self.master_layout.addWidget(bar_container)
        self.master_layout.addSpacing(10)

    def update_scripts(
        self,
        scripts: Sequence[d.Script],
        commands: Mapping[str, str] | None = None,
    ) -> None:
        """Refresh the single ordered card list while preserving expanded cards."""
        expanded = {
            identity
            for identity, card in self.cards.items()
            if isValid(card) and isValid(card.expand_button) and card.expand_button.isChecked()
        }
        while (item := self.card_layout.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None and widget is not self.empty_state and isValid(widget):
                widget.hide()
                widget.deleteLater()
        self.cards.clear()
        self.scripts = tuple(scripts)
        self.commands = dict(commands or {})
        self.empty_state.setVisible(not self.scripts)
        self.card_layout.addWidget(self.empty_state)

        for script in self.scripts:
            card = ScriptCard(script, self.commands, self)
            self.cards[script.id] = card
            card.play_requested.connect(self.play_requested)
            card.stop_requested.connect(self.stop_requested)
            card.enabled_requested.connect(self.enabled_requested)
            card.edit_requested.connect(self.edit_requested)
            card.export_requested.connect(self.export_requested)
            card.remove_requested.connect(self.remove_requested)
            card.detail_requested.connect(self.detail_requested)
            card.expand_button.setChecked(script.id in expanded)
            self.card_layout.addWidget(card)
        self._apply_execution_state()

    def update_runs(
        self,
        runs: Sequence[object],
        active_ids: Sequence[str] = (),
        *,
        active_phases: Mapping[str, str] | None = None,
    ) -> None:
        """Refresh execution records for cards and the separate history dialog."""
        selected = self._selected_run_id()
        self.runs = tuple(runs)
        self.active_ids = set(active_ids)
        self.active_phases = dict(active_phases or {})
        self._apply_execution_state()
        self._refresh_history(selected)

    def set_automatic_pending(self, script_id: str, pending: bool = True) -> None:
        """Disable one card's switch while its setting is being saved."""
        card = self.cards.get(script_id)
        if card is not None:
            card.set_automatic_enabled(not pending)

    def _apply_execution_state(self) -> None:
        for script_id, card in self.cards.items():
            script_runs = tuple(
                run for run in self.runs if getattr(run, "script_id", None) == script_id
            )
            active_runs = tuple(
                run for run in script_runs if getattr(run, "id", None) in self.active_ids
            )
            card.set_execution_state(script_runs, active_runs, self.active_phases)

    def open_history(self) -> None:
        """Open the execution history outside the main card list."""
        if self.history_dialog is None:
            self._create_history_dialog()
        dialog = self.history_dialog
        if dialog is None:
            return
        self._refresh_history(self._selected_run_id())
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        if self.run_list is not None:
            self.run_list.setFocus()

    def _create_history_dialog(self) -> None:
        dialog = QDialog(self.window())
        apply_fluent_dialog_theme(dialog)
        dialog.setWindowTitle(tr("Execution history"))
        dialog.resize(760, 500)
        layout = QVBoxLayout(dialog)
        self.run_list = ListWidget(dialog)
        layout.addWidget(self.run_list)

        buttons = QHBoxLayout()
        self.stop = PushButton(tr("Stop"), dialog)
        self.detail = PushButton(tr("Details"), dialog)
        self.dismiss = PushButton(tr("Remove from history"), dialog)
        for button in (self.stop, self.detail, self.dismiss):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.stop.clicked.connect(self._stop)
        self.detail.clicked.connect(self._detail)
        self.dismiss.clicked.connect(self._dismiss)
        self.run_list.currentRowChanged.connect(self._selection)
        self.history_dialog = dialog
        self._refresh_history()

    def _refresh_history(self, selected: str | None = None) -> None:
        if self.run_list is None:
            return
        self.run_list.clear()
        for run in self.runs:
            status = (
                tr("Stopping")
                if self.active_phases.get(getattr(run, "id", "")) == "stopping"
                else getattr(run, "status", "")
            )
            label = " · ".join(
                str(part)
                for part in (
                    getattr(run, "script_name", ""),
                    getattr(run, "trigger_name", ""),
                    getattr(run, "started_at", ""),
                    status,
                    getattr(run, "id", "")[:8],
                )
                if part
            )
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, getattr(run, "id", ""))
            self.run_list.addItem(item)
            if getattr(run, "id", None) == selected:
                self.run_list.setCurrentItem(item)
        self._selection()

    def _selected_run_id(self) -> str | None:
        if self.run_list is None or self.run_list.currentItem() is None:
            return None
        return self.run_list.currentItem().data(Qt.ItemDataRole.UserRole)

    def _selection(self, *_: object) -> None:
        run_id = self._selected_run_id()
        if self.stop is not None:
            self.stop.setEnabled(
                run_id in self.active_ids and self.active_phases.get(run_id) != "stopping"
            )
        if self.detail is not None:
            self.detail.setEnabled(run_id is not None)
        if self.dismiss is not None:
            self.dismiss.setEnabled(run_id is not None and run_id not in self.active_ids)

    def _stop(self) -> None:
        run_id = self._selected_run_id()
        if run_id is not None:
            self.stop_requested.emit(run_id)

    def _detail(self) -> None:
        run_id = self._selected_run_id()
        if run_id is not None:
            self.detail_requested.emit(run_id)

    def _dismiss(self) -> None:
        run_id = self._selected_run_id()
        if run_id is not None:
            self.dismiss_requested.emit(run_id)

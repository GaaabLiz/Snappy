"""One Fluent Scripts page containing the saved script cards and run history."""

from collections.abc import Mapping, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    CaptionLabel,
    CommandBar,
    FluentIcon,
    RoundMenu,
    TransparentDropDownPushButton,
)
from shiboken6 import isValid

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_history import ExecutionSummary
from snappy.view.common.frame import SnappyQFrame
from snappy.view.execution_history import ExecutionHistoryDialog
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
    history_refresh_requested = Signal()
    history_page_requested = Signal()
    history_detail_requested = Signal(str)
    history_folder_requested = Signal(str)
    history_logs_requested = Signal(str)
    history_recovery_requested = Signal(str)
    tree_recovery_requested = Signal()
    history_terminal_requested = Signal(str, str)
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

        self.definition_issues = CaptionLabel("", self)
        self.definition_issues.setWordWrap(True)
        self.definition_issues.setTextFormat(Qt.TextFormat.PlainText)
        self.definition_issues.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.definition_issues.hide()
        self.master_layout.addWidget(self.definition_issues)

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
        self.runs: tuple[ExecutionSummary, ...] = ()
        self.active_ids: set[str] = set()
        self.active_phases: dict[str, str] = {}
        self.history_dialog: ExecutionHistoryDialog | None = None
        self.history_terminals: set[tuple[str, str]] = set()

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
        self.tree_recovery_action = Action(
            FluentIcon.HISTORY,
            tr("Recovery copies"),
            triggered=lambda _: self.tree_recovery_requested.emit(),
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
        self.bar.addAction(self.tree_recovery_action)
        self.bar.setMinimumWidth(self.bar.suitableWidth())
        bar_layout.addWidget(self.bar)
        self.master_layout.addWidget(bar_container)
        self.master_layout.addSpacing(10)

    def update_definition_issues(self, issues: Sequence[str]) -> None:
        """Show persisted resources and recovery files that need attention."""
        self.definition_issues.setText(
            "\n".join((tr("Unavailable definitions"), *issues)) if issues else ""
        )
        self.definition_issues.setVisible(bool(issues))
        self.empty_state.setVisible(not self.scripts and not issues)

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
        runs: Sequence[ExecutionSummary],
        active_ids: Sequence[str] = (),
        *,
        active_phases: Mapping[str, str] | None = None,
        terminals: Sequence[tuple[str, str]] = (),
        total_count: int | None = None,
        page_index: int | None = None,
        detail=None,
    ) -> None:
        """Refresh execution records for cards and the separate history dialog."""
        self.runs = tuple(runs)
        self.active_ids = set(active_ids)
        self.active_phases = dict(active_phases or {})
        self.history_terminals = set(terminals)
        self._apply_execution_state()
        self._refresh_history(total_count=total_count, page_index=page_index, detail=detail)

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

    def open_history(self, run_id: str | None = None) -> None:
        """Open the shared history window, optionally selecting a run."""
        if self.history_dialog is None:
            dialog = ExecutionHistoryDialog(self.window())
            dialog.stop_requested.connect(self.stop_requested)
            dialog.dismiss_requested.connect(self.dismiss_requested)
            dialog.folder_requested.connect(self.history_folder_requested)
            dialog.logs_requested.connect(self.history_logs_requested)
            dialog.recovery_requested.connect(self.history_recovery_requested)
            dialog.terminal_requested.connect(self.history_terminal_requested)
            dialog.refresh_requested.connect(self.history_refresh_requested)
            dialog.page_requested.connect(self.history_page_requested)
            dialog.detail_requested.connect(self.history_detail_requested)
            self.history_dialog = dialog
        dialog = self.history_dialog
        self._refresh_history()
        if run_id is not None:
            dialog.select_execution(run_id)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _refresh_history(self, *, total_count=None, page_index=None, detail=None) -> None:
        if self.history_dialog is not None:
            phases = {
                run_id: self.active_phases.get(run_id, "running") for run_id in self.active_ids
            }
            self.history_dialog.update_runs(
                self.runs,
                phases,
                self.history_terminals,
                total_count=total_count,
                page_index=page_index,
                detail=detail,
            )

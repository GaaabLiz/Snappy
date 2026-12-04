"""Connect script configuration and manual execution to the dashboard."""

from dataclasses import replace
from functools import partial
from pathlib import Path
from sqlite3 import Error as DatabaseError

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget
from qfluentwidgets import InfoBar, InfoBarPosition

from snappy.application.app import PATH_SCRIPTS
from snappy.application.i18n import tr
from snappy.model.dashboard import DashboardModel
from snappy.model.script_management.domain import (
    Command,
    CreateBackup,
    ReplaceText,
    RunCommands,
    RunRecord,
    Script,
    ScriptConfiguration,
    Trigger,
    Variable,
)
from snappy.model.script_management.service import ScriptService
from snappy.model.script_management.storage import ScriptStore, validate_configuration
from snappy.view.script_management.editors import CommandEditor, DefinitionsDialog, VariableEditor
from snappy.view.script_management.page import ScriptsPage, show_table
from snappy.view.script_management.wizard import TRIGGER_NAMES, ScriptWizard
from snappy.view.util.confirmation import ConfirmationSection, confirm_operation

_CONFIG_ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError)


class ScriptsController(QObject):
    def __init__(self, dashboard: DashboardModel, parent: QWidget):
        super().__init__(parent)
        self.dashboard = dashboard
        self.parent_window = parent
        self.view = ScriptsPage()
        self.store = ScriptStore(PATH_SCRIPTS)
        self.service = ScriptService(self.store)
        self.config = ScriptConfiguration()
        self._running_manual = False

        self.view.create_action.triggered.connect(lambda: self._edit_script(None))
        self.view.edit.triggered.connect(self._edit_selected)
        self.view.remove.triggered.connect(self._remove)
        self.view.run.triggered.connect(self._run)
        self.view.variables.triggered.connect(self._manage_variables)
        self.view.commands.triggered.connect(self._manage_commands)
        self.view.history.triggered.connect(self._show_history)
        self.view.triggers.triggered.connect(self._show_triggers)
        self.view.table.itemSelectionChanged.connect(self._update_actions)
        self.view.table.itemDoubleClicked.connect(self._edit_selected)

        self.service.output.connect(self.view.append_output)
        self.service.warning.connect(self._warn)
        self.service.finished.connect(self._finish_output)
        self._reload()

    def _warn(self, message: str):
        InfoBar.warning(
            tr("Scripts"),
            message,
            parent=self.parent_window,
            position=InfoBarPosition.TOP_RIGHT,
            duration=6000,
        )

    def _reload(self) -> bool:
        try:
            config = self.store.load()
        except _CONFIG_ERRORS as error:
            self._warn(tr("Could not load scripts: {error}", error=str(error)))
            return False
        if config != self.config or self.view.table.rowCount() == 0:
            row = self.view.table.currentRow()
            self.config = config
            self.view.update_scripts(config.scripts)
            if 0 <= row < len(config.scripts):
                self.view.table.selectRow(row)
        self._update_actions()
        return True

    def _save(self, config: ScriptConfiguration) -> None:
        try:
            self.store.save(config, expected=self.config)
        except _CONFIG_ERRORS as error:
            self._warn(tr("Could not save scripts: {error}", error=str(error)))
        self._reload()

    def _selected(self) -> Script | None:
        row = self.view.table.currentRow()
        if 0 <= row < len(self.config.scripts):
            return self.config.scripts[row]
        return None

    def _update_actions(self):
        script = self._selected()
        self.view.edit.setEnabled(script is not None)
        self.view.remove.setEnabled(script is not None)
        self.view.run.setEnabled(
            script is not None
            and script.enabled
            and script.trigger is None
            and not self._running_manual
        )

    def _edit_selected(self):
        if (script := self._selected()) is not None:
            self._edit_script(script.id)

    def _edit_script(self, script_id: str | None):
        if not self._reload():
            return
        script = next((item for item in self.config.scripts if item.id == script_id), None)
        if script_id and script is None:
            return
        catalogue_path = self.dashboard.snap_catalogue.path_catalogue
        if script and script.catalogue_path and Path(script.catalogue_path) != catalogue_path:
            self._warn(tr("Open this script's catalogue before editing it."))
            return
        cached = self.dashboard.get_cached_data()
        snapshots = cached.snapshots if cached is not None else []
        dialog = ScriptWizard(self.config, catalogue_path, snapshots, self.view.window(), script)
        if dialog.exec() and dialog.result_config is not None:
            self._save(dialog.result_config)

    def _remove(self):
        selected = self._selected()
        if selected is None or not self._reload():
            return
        remaining = tuple(script for script in self.config.scripts if script.id != selected.id)
        if len(remaining) == len(self.config.scripts):
            return
        if confirm_operation(
            self.view.window(),
            tr("Remove script"),
            tr("Remove this script from Snappy?"),
            tr("Remove"),
            [ConfirmationSection(tr("Script"), [selected.name])],
        ):
            self._save(replace(self.config, scripts=remaining))

    def _manage_variables(self):
        if not self._reload():
            return

        def edit(parent: QWidget, item: Variable | None):
            dialog = VariableEditor(parent, item)
            return dialog.get_variable() if dialog.exec() else None

        def validate(items: tuple[Variable, ...]):
            used = {name for command in self.config.commands for name in command.variables}
            missing = used - {item.key for item in items}
            if missing:
                commands = [
                    command.name
                    for command in self.config.commands
                    if missing.intersection(command.variables)
                ]
                raise ValueError(tr("Variables still used by: {names}", names=", ".join(commands)))
            validate_configuration(replace(self.config, variables=items))

        dialog = DefinitionsDialog(
            tr("Manage variables"),
            self.view.window(),
            self.config.variables,
            lambda variable: variable.key,
            edit,
            validate,
        )
        if dialog.exec():
            self._save(replace(self.config, variables=tuple(dialog.items)))

    def _manage_commands(self):
        if not self._reload():
            return

        def edit(parent: QWidget, item: Command | None):
            dialog = CommandEditor(parent, self.config.variables, item)
            return dialog.get_command() if dialog.exec() else None

        def validate(items: tuple[Command, ...]):
            ids = {item.id for item in items}
            affected = [
                script.name
                for script in self.config.scripts
                if isinstance(script.action, RunCommands) and set(script.action.command_ids) - ids
            ]
            if affected:
                raise ValueError(tr("Commands still used by: {names}", names=", ".join(affected)))
            validate_configuration(replace(self.config, commands=items))

        dialog = DefinitionsDialog(
            tr("Manage commands"),
            self.view.window(),
            self.config.commands,
            lambda command: command.name,
            edit,
            validate,
        )
        if dialog.exec():
            self._save(replace(self.config, commands=tuple(dialog.items)))

    def _run(self):
        selected = self._selected()
        if selected is None or not self._reload():
            return
        script = next((item for item in self.config.scripts if item.id == selected.id), None)
        if script is None or script.trigger is not None or not script.enabled:
            return
        catalogue = self.dashboard.snap_catalogue
        action = script.action
        if isinstance(action, RunCommands):
            commands = {command.id: command for command in self.config.commands}
            sections = [
                ConfirmationSection(
                    tr("Working directory"), [action.working_directory or self.store.path]
                ),
                *(
                    ConfirmationSection(
                        commands[key].name, [commands[key].executable, commands[key].text]
                    )
                    for key in action.command_ids
                ),
            ]
        elif isinstance(action, ReplaceText):
            sections = [ConfirmationSection(tr("Local file"), [action.path])]
        elif isinstance(action, CreateBackup):
            sections = [
                ConfirmationSection(tr("Snapshot"), [action.snapshot_id]),
                ConfirmationSection(
                    tr("Backup source"),
                    [tr("Local folders") if action.local else tr("Stored snapshot")],
                ),
                ConfirmationSection(
                    tr("Backup folder"), [catalogue.settings.backup_path or tr("Not configured")]
                ),
            ]
        if not confirm_operation(
            self.view.window(),
            tr("Run script"),
            tr("You are about to run “{name}”.", name=script.name),
            tr("Run"),
            sections,
        ):
            return
        if self.dashboard.operation_active:
            self.dashboard.signal_on_update_already_running.emit()
            return
        self._running_manual = True
        self.view.begin_output(script.name)
        self._update_actions()
        started = self.dashboard.run_heavy_operation(
            tr("Run script"),
            script.name,
            partial(self.service.run, catalogue, self.config, script),
            update_dashboard=isinstance(action, CreateBackup),
        )
        if not started:
            self._running_manual = False
            self.view.finish_output(
                RunRecord("", script.name, None, 0, False, reason=tr("The script could not start."))
            )
            self._update_actions()

    def _finish_output(self, run: RunRecord):
        if run.trigger is None and self._running_manual:
            self._running_manual = False
            self.view.finish_output(run)
            self._update_actions()
            if not run.success:
                self._warn(run.reason)

    def _show_history(self):
        try:
            history = self.store.history()
        except (OSError, DatabaseError) as error:
            self._warn(tr("Could not load script history: {error}", error=str(error)))
            return
        show_table(
            self.view.window(),
            tr("Execution history"),
            [
                tr("Date and time"),
                tr("Script"),
                tr("Run"),
                tr("Duration"),
                tr("Status"),
                tr("Exit code"),
            ],
            [
                (
                    run.date,
                    run.script_name,
                    tr(TRIGGER_NAMES[run.trigger]) if run.trigger else tr("Manually"),
                    tr("{seconds:.2f} s", seconds=run.duration),
                    tr("Script completed") if run.success else run.reason,
                    str(run.code) if run.code is not None else "",
                )
                for run in history
            ],
        )

    def _show_triggers(self):
        common = tr("Catalogue, outcome, snapshot ID and name")
        show_table(
            self.view.window(),
            tr("Trigger list"),
            [tr("Trigger"), tr("Parameters")],
            [
                (
                    tr(name),
                    tr("{common}, confirmed associated folders", common=common)
                    if trigger is Trigger.SNAPSHOT_INSTALLED
                    else tr("{common}, archive path", common=common)
                    if trigger in (Trigger.BACKUP_CREATED, Trigger.BACKUP_DELETED)
                    else common,
                )
                for trigger, name in TRIGGER_NAMES.items()
            ],
        )

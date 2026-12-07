"""Connect script configuration and manual execution to the dashboard."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from sqlite3 import Error as DatabaseError
from threading import Event

from loguru import logger
from pylizlib.core.os.snap import SnapshotCatalogue
from pylizlib.qt.handler.operation_core import GenericTask, Operation
from pylizlib.qt.handler.operation_domain import OperationInfo
from pylizlib.qt.handler.operation_runner import OperationRunner, RunnerStatistics
from pylizlib.qtfw.ui.notifications import notify
from PySide6.QtCore import QObject, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget
from qfluentwidgets import InfoBarIcon
from shiboken6 import isValid

from snappy.application.app import PATH_SCRIPTS, AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.domain.scripts import (
    Command,
    CreateBackup,
    ReplacementTarget,
    ReplaceText,
    RunCommands,
    RunRecord,
    Script,
    ScriptConfiguration,
    ScriptPresentation,
    Variable,
)
from snappy.model.dashboard import DashboardModel
from snappy.model.history import ActionCategory, ActionType, log_action, log_script_execution
from snappy.model.script_management import bundle
from snappy.model.script_management.actions import plan_replacement
from snappy.model.script_management.service import ScriptService
from snappy.model.script_management.storage import ScriptStore, validate_configuration
from snappy.view.script_execution import ExecutionHistoryDialog, ScriptRunDetails
from snappy.view.scripts import ScriptsPage
from snappy.view.scripts_commands import CommandEditor, CommandsDialog
from snappy.view.scripts_wizard_dialog import ScriptWizard
from snappy.view.util.confirmation import ConfirmationSection, confirm_operation

_CONFIG_ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError)


@dataclass
class _ActiveRun:
    script: Script
    stop_requested: Event | None
    log_id: str = ""
    commands: tuple[tuple[str, str, str, str], ...] = ()


class ScriptsController(QObject):
    cli_finished = Signal()
    configuration_changed = Signal(object)
    _history_ready = Signal(object, object)
    _history_error = Signal(str)

    def __init__(self, dashboard: DashboardModel, parent: QWidget):
        super().__init__(parent)
        self.dashboard = dashboard
        self.parent_window = parent
        self.view = ScriptsPage()
        self.store = ScriptStore(PATH_SCRIPTS)
        self.service = ScriptService(self.store, application_path=PATH_SCRIPTS.parent)
        self.config = ScriptConfiguration()
        self._latest_execution_dates: dict[str, str] = {}
        self._session_execution_dates: dict[str, str] = {}
        self._history_generation = 0
        self._active_run: _ActiveRun | None = None
        self._cli_runner = OperationRunner(abort_all_on_error=True)
        self._cli_runner.setParent(self)
        self._cli_runner.runner_finish.connect(self._cli_run_finished)
        application = QApplication.instance()
        if application is not None:
            application.aboutToQuit.connect(self._stop_cli_on_quit)
        self._live_output: ScriptRunDetails | None = None
        self._display_context = None
        self.service.activity_changed.connect(self.view.set_active_run_count)

        self.view.create_action.triggered.connect(lambda: self._edit_script(None))
        self.view.edit_requested.connect(self._edit_script)
        self.view.remove_requested.connect(self._remove)
        self.view.run_requested.connect(self._run)
        self.view.stop_requested.connect(self._stop_run)
        self.view.monitor_requested.connect(self._monitor_run)
        self.view.enabled_requested.connect(self._set_enabled)
        self.view.variables.triggered.connect(self._manage_variables)
        self.view.commands.triggered.connect(self._manage_commands)
        self.view.history.triggered.connect(self.show_history)
        self.view.import_action.triggered.connect(self._import_script)
        self.view.export_requested.connect(self._export_script)
        self.view.latest_requested.connect(self._show_latest)
        self.view.shown.connect(self._on_shown)
        self.dashboard.signal_on_updated_data_available.connect(self._render)
        self.dashboard.signal_on_catalogue_invalidated.connect(self._render)

        self._history_ready.connect(self._display_history_result)
        self._history_error.connect(self._error)
        self.service.command_update.connect(self._update_live_commands)
        self.service.warning.connect(self._warn)
        self.service.finished.connect(self._notify_result)
        self._reload()
        AppSettings.script_log_retention_days.valueChanged.connect(self._expire_logs)
        self._log_cleanup_timer = QTimer(self)
        self._log_cleanup_timer.setInterval(60 * 60 * 1000)
        self._log_cleanup_timer.timeout.connect(self._expire_logs)
        self._log_cleanup_timer.start()
        self._expire_logs()

    def _expire_logs(self):
        if not app_settings.get(AppSettings.script_log_retention_days):
            return
        store = self.store

        def clean():
            try:
                store.expire_logs(app_settings.get(AppSettings.script_log_retention_days))
            except (OSError, DatabaseError):
                logger.exception("Could not expire script logs")

        QThreadPool.globalInstance().start(clean)

    def _warn(self, message: str):
        notify(
            self.parent_window,
            InfoBarIcon.WARNING,
            tr("Scripts"),
            message,
            duration=6000,
        )

    def _error(self, message: str):
        notify(
            self.parent_window,
            InfoBarIcon.ERROR,
            tr("Scripts"),
            message,
            duration=-1,
        )

    def _reload(self, *, refresh_history: bool = False) -> bool:
        try:
            config = self.store.load()
        except _CONFIG_ERRORS as error:
            logger.error("Script configuration load failed error_type={}", type(error).__name__)
            self._error(tr("Could not load scripts: {error}", error=str(error)))
            return False
        config_changed = config != self.config
        self.config = config
        if config_changed:
            self.configuration_changed.emit(config)
        if refresh_history or config_changed:
            self._load_latest_execution_dates()
        self._render()
        return True

    def _on_shown(self):
        self._reload(refresh_history=True)

    def _load_latest_execution_dates(self):
        """Read the execution history off the GUI thread and map it to script IDs."""
        self._history_generation += 1
        generation = self._history_generation

        def apply(history: list[tuple[int, RunRecord]]):
            if generation != self._history_generation:
                return
            names = {script.id: script.name for script in self.config.scripts}
            name_counts = Counter(names.values())
            legacy_ids = {
                name: script_id for script_id, name in names.items() if name_counts[name] == 1
            }
            latest: dict[str, str] = {}
            for _, run in history:
                script_id = run.script_id or legacy_ids.get(run.script_name)
                if script_id and run.date and script_id not in latest:
                    latest[script_id] = run.date
            latest.update(self._session_execution_dates)
            self._latest_execution_dates = latest
            self._render()

        self._read_history(self.store.history_summaries, apply)

    def _render(self):
        cached = self.dashboard.get_cached_data()
        catalogue_path = self.dashboard.snap_catalogue.path_catalogue
        snapshots = tuple(cached.snapshots) if cached is not None else ()
        context = (
            self.config,
            catalogue_path,
            snapshots,
            tuple(sorted(self._latest_execution_dates.items())),
        )
        if context != self._display_context:
            self._display_context = context
            self.view.update_scripts(
                self.config,
                catalogue_path,
                snapshots,
                self._latest_execution_dates,
            )

    def _save(
        self,
        config: ScriptConfiguration,
        *,
        expected: ScriptConfiguration | None = None,
        imported_script_id: str | None = None,
    ) -> bool:
        previous = expected if expected is not None else self.config
        try:
            self.store.save(config, expected=previous)
        except _CONFIG_ERRORS as error:
            logger.error("Script configuration save failed error_type={}", type(error).__name__)
            self._error(tr("Could not save scripts: {error}", error=str(error)))
            self._reload()
            return False

        self._log_configuration_changes(previous, config, imported_script_id=imported_script_id)
        self._reload()
        return True

    @staticmethod
    def _definition_change_summary(
        before: tuple[Variable, ...] | tuple[Command, ...],
        after: tuple[Variable, ...] | tuple[Command, ...],
        key_attribute: str,
        label_attribute: str,
    ) -> str:
        before_by_key = {getattr(item, key_attribute): item for item in before}
        after_by_key = {getattr(item, key_attribute): item for item in after}
        common = before_by_key.keys() & after_by_key.keys()
        added = [
            getattr(after_by_key[key], label_attribute) for key in after_by_key.keys() - common
        ]
        removed = [
            getattr(before_by_key[key], label_attribute) for key in before_by_key.keys() - common
        ]
        changed = [
            getattr(after_by_key[key], label_attribute)
            for key in common
            if before_by_key[key] != after_by_key[key]
        ]
        details: list[str] = []
        if added:
            details.append(tr("Added: {items}", items=", ".join(sorted(added))))
        if changed:
            details.append(tr("Updated: {items}", items=", ".join(sorted(changed))))
        if removed:
            details.append(tr("Removed: {items}", items=", ".join(sorted(removed))))
        if not details and tuple(before_by_key) != tuple(after_by_key):
            return tr("Order changed")
        return "; ".join(details)

    @staticmethod
    def _log_configuration_changes(
        previous: ScriptConfiguration,
        current: ScriptConfiguration,
        *,
        imported_script_id: str | None = None,
    ) -> None:
        old_scripts = {script.id: script for script in previous.scripts}
        new_scripts = {script.id: script for script in current.scripts}
        for script_id, script in new_scripts.items():
            old_script = old_scripts.get(script_id)
            if old_script is None:
                action = (
                    ActionType.SCRIPT_IMPORTED
                    if script_id == imported_script_id
                    else ActionType.SCRIPT_CREATED
                )
                log_action(ActionCategory.SCRIPTS, action, script.name)
                continue
            if replace(old_script, enabled=script.enabled) != script:
                changed_fields = []
                if old_script.name != script.name:
                    changed_fields.append(tr("Name"))
                if old_script.action != script.action:
                    changed_fields.append(tr("Action"))
                if old_script.trigger != script.trigger:
                    changed_fields.append(tr("Trigger"))
                if old_script.catalogue_path != script.catalogue_path:
                    changed_fields.append(tr("Catalogue"))
                if (
                    old_script.snapshot_id != script.snapshot_id
                    or old_script.snapshot_ids != script.snapshot_ids
                ):
                    changed_fields.append(tr("Snapshots"))
                if old_script.snapshot_tags != script.snapshot_tags:
                    changed_fields.append(tr("Tags"))
                details = tr(
                    "Script: {name} · Changed: {items}",
                    name=script.name,
                    items=", ".join(changed_fields),
                )
                log_action(ActionCategory.SCRIPTS, ActionType.SCRIPT_UPDATED, details)
            if old_script.enabled != script.enabled:
                action = ActionType.SCRIPT_ENABLED if script.enabled else ActionType.SCRIPT_DISABLED
                log_action(ActionCategory.SCRIPTS, action, script.name)

        for script_id, script in old_scripts.items():
            if script_id not in new_scripts:
                log_action(ActionCategory.SCRIPTS, ActionType.SCRIPT_DELETED, script.name)

        if set(old_scripts) == set(new_scripts) and tuple(old_scripts) != tuple(new_scripts):
            log_action(
                ActionCategory.SCRIPTS,
                ActionType.SCRIPT_ORDER_UPDATED,
                tr("Script order changed"),
            )

        variables = ScriptsController._definition_change_summary(
            previous.variables, current.variables, "key", "key"
        )
        if variables:
            log_action(ActionCategory.SCRIPTS, ActionType.SCRIPT_VARIABLES_UPDATED, variables)

        commands = ScriptsController._definition_change_summary(
            previous.commands, current.commands, "id", "name"
        )
        if commands:
            log_action(ActionCategory.SCRIPTS, ActionType.SCRIPT_COMMANDS_UPDATED, commands)

    def _find_script(self, script_id: str) -> Script | None:
        return next((item for item in self.config.scripts if item.id == script_id), None)

    def _set_enabled(self, script_id: str, enabled: bool):
        if self._reload() and (script := self._find_script(script_id)) is not None:
            if script.trigger is not None and script.enabled != enabled:
                logger.debug(
                    "Script enabled state requested script_id={} enabled={}", script_id, enabled
                )
                scripts = tuple(
                    replace(item, enabled=enabled) if item.id == script_id else item
                    for item in self.config.scripts
                )
                self._save(replace(self.config, scripts=scripts))
        # Restore the persisted state if saving failed.
        if (card := self.view.cards.get(script_id)) is not None:
            card.sync_switch()

    def _edit_script(self, script_id: str | None):
        if not self._reload():
            return
        script = self._find_script(script_id) if script_id is not None else None
        if script_id and script is None:
            return
        catalogue_path = self.dashboard.snap_catalogue.path_catalogue
        if script and not script.applies_to_catalogue(catalogue_path):
            self._warn(tr("Open this script's catalogue before editing it."))
            return
        cached = self.dashboard.get_cached_data()
        snapshots = cached.snapshots if cached is not None else []
        dialog = ScriptWizard(
            self.config,
            catalogue_path,
            snapshots,
            self.view.window(),
            script,
            save_variable=self._create_variable,
        )
        if dialog.exec() and dialog.result_config is not None:
            self._save(dialog.result_config)

    def _remove(self, script_id: str):
        if not self._reload() or (script := self._find_script(script_id)) is None:
            return
        remaining = tuple(item for item in self.config.scripts if item.id != script_id)
        if confirm_operation(
            self.view.window(),
            tr("Remove script"),
            tr("Remove this script from Snappy?"),
            tr("Remove"),
            [ConfirmationSection(tr("Script"), [script.name])],
        ):
            self._save(replace(self.config, scripts=remaining))

    def _create_variable(self, variable: Variable):
        previous = self.config
        updated = replace(previous, variables=(*previous.variables, variable))
        self.store.save(updated, expected=previous)
        self._log_configuration_changes(previous, updated)
        self.config = updated

    def _manage_variables(self):
        if not self._reload():
            return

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

        variables = self.view.manage_variables(self.config.variables, validate)
        if variables is not None:
            self._save(replace(self.config, variables=variables))

    def _manage_commands(self):
        if not self._reload():
            return

        def edit(parent: QWidget, item: Command | None):
            dialog = CommandEditor(
                parent, self.config.variables, item, save_variable=self._create_variable
            )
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

        dialog = CommandsDialog(
            self.view.window(),
            self.config.commands,
            edit,
            validate,
        )
        if dialog.exec():
            self._save(replace(self.config, commands=tuple(dialog.items)))

    def _run(self, script_id: str):
        if self._active_run is not None or not self._reload():
            return
        script = self._find_script(script_id)
        if script is None or script.trigger is not None:
            return
        catalogue = self.dashboard.snap_catalogue
        config = self.config
        if isinstance(script.action, ReplaceText):
            self.dashboard.run_heavy_operation(
                tr("Run script"),
                tr("Checking target files…"),
                partial(plan_replacement, script.action, catalogue),
                update_dashboard=False,
                on_result=lambda targets: self._confirm_run(script, config, catalogue, targets),
            )
            return
        self._confirm_run(script, config, catalogue)

    def _confirm_run(
        self,
        script: Script,
        config: ScriptConfiguration,
        catalogue: SnapshotCatalogue,
        confirmed_targets: tuple[ReplacementTarget, ...] | None = None,
    ):
        action = script.action
        if isinstance(action, RunCommands):
            commands = {command.id: command for command in config.commands}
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
            assert confirmed_targets is not None
            sections = [
                ConfirmationSection(tr("Files"), [target.path for target in confirmed_targets])
            ]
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
        if self._active_run is not None:
            return
        if self.dashboard.operation_active and not isinstance(action, RunCommands):
            self.dashboard.signal_on_update_already_running.emit()
            return
        stop_requested = Event() if isinstance(action, RunCommands) else None
        logger.info(
            "Manual script queued script_id={} cli={}", script.id, stop_requested is not None
        )
        self._active_run = _ActiveRun(script, stop_requested)
        self._update_run_controls()
        execute = partial(
            self.service.run,
            catalogue,
            config,
            script,
            confirmed_targets=confirmed_targets,
            is_cancelled=stop_requested.is_set if stop_requested is not None else None,
            announce_finished=stop_requested is None,
        )
        if stop_requested is not None:
            if app_settings.get(AppSettings.script_live_output):
                self._monitor_run(script.id)
            self._start_cli(script, execute)
            return
        started = self.dashboard.run_heavy_operation(
            tr("Run script"),
            script.name,
            execute,
            update_dashboard=isinstance(action, CreateBackup),
        )
        if not started:
            self._notify_result(
                RunRecord(
                    "",
                    script.name,
                    None,
                    0,
                    False,
                    reason=tr("The script could not start."),
                    script_id=script.id,
                )
            )

    def _start_cli(self, script: Script, execute: Callable[[], RunRecord]):
        runner = self._cli_runner
        runner.clear()
        info = OperationInfo(script.name, tr("Run script"))
        runner.add(Operation([GenericTask(script.name, lambda: execute())], info))
        try:
            runner.start()
        except Exception as error:
            logger.error(
                "Script worker launch failed script_id={} error_type={}",
                script.id,
                type(error).__name__,
            )
            runner.clear()
            self._notify_result(
                RunRecord("", script.name, None, 0, False, reason=str(error), script_id=script.id)
            )

    @Slot(object)
    def _cli_run_finished(self, stats: RunnerStatistics):
        active = self._active_run
        if active is None:
            return
        results = stats.operations[0].get_task_results() if stats.operations else []
        result = results[0] if results else None
        if not isinstance(result, RunRecord):
            result = RunRecord(
                "",
                active.script.name,
                None,
                0,
                False,
                script_id=active.script.id,
                reason=str(stats.get_first_error() or tr("The script could not start.")),
            )
        self._notify_result(result)

    @property
    def cli_running(self) -> bool:
        return self._active_run is not None and self._active_run.stop_requested is not None

    @Slot()
    def _stop_cli_on_quit(self):
        active = self._active_run
        if active is not None and active.stop_requested is not None:
            active.stop_requested.set()
            self._cli_runner.thread_pool.waitForDone()

    def _update_run_controls(self):
        active = self._active_run
        if active is None:
            self.view.set_running(False)
        else:
            stop = active.stop_requested
            self.view.set_running(
                True,
                script_id=active.script.id,
                stoppable=stop is not None,
                stopping=stop is not None and stop.is_set(),
            )

    def _stop_run(self, script_id: str):
        active = self._active_run
        if active is None or active.script.id != script_id or active.stop_requested is None:
            return
        logger.info("Manual script stop requested script_id={}", script_id)
        log_action(ActionCategory.SCRIPTS, ActionType.SCRIPT_STOP_REQUESTED, active.script.name)
        active.stop_requested.set()
        self._update_run_controls()
        if self._live_output is not None:
            self._live_output.show_stopping()

    @Slot()
    def stop_active_cli(self):
        """Stop the active command script after a confirmed application close."""
        active = self._active_run
        if (
            active is not None
            and active.stop_requested is not None
            and not active.stop_requested.is_set()
        ):
            self._stop_run(active.script.id)

    def _monitor_run(self, script_id: str):
        active = self._active_run
        if active is None or active.script.id != script_id:
            return
        window = self._live_output
        logger.debug("Opening script monitor script_id={} reuse={}", script_id, window is not None)
        if window is None:
            window = ScriptRunDetails(
                active.script.name,
                self.parent_window,
                live=True,
                stoppable=active.stop_requested is not None,
                logs_root=self.store.path / "Logs",
                action=active.script,
            )
            self._live_output = window
            window.finished.connect(self._close_live_output)
            window.stop_requested.connect(partial(self._stop_run, script_id))
            window.set_commands(active.log_id, active.commands)
            if active.stop_requested is not None and active.stop_requested.is_set():
                window.show_stopping()
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def _update_live_commands(self, log_id, commands):
        active = self._active_run
        if active is None:
            return
        active.log_id = log_id
        active.commands = commands
        if self._live_output is not None:
            self._live_output.set_commands(log_id, commands)

    def _close_live_output(self, _result: int):
        self._live_output = None

    def _notify_result(self, run: RunRecord):
        # Service executions are recorded in _record_run; synthetic start failures have no date.
        if not run.date:
            log_script_execution(run)
        script_id = run.script_id
        if not script_id:
            matches = [
                script.id for script in self.config.scripts if script.name == run.script_name
            ]
            script_id = matches[0] if len(matches) == 1 else ""
        if script_id and run.date:
            self._session_execution_dates[script_id] = run.date
            self._latest_execution_dates[script_id] = run.date
            self._render()

        active = self._active_run
        if run.trigger is None and active is not None and run.script_id == active.script.id:
            self._active_run = None
            self._update_run_controls()
            if self._live_output is not None:
                self._live_output.show_result(run)
                self._live_output.finished.disconnect(self._close_live_output)
                self._live_output = None
            if active.stop_requested is not None:
                self.cli_finished.emit()

        if run.cancelled:
            notify(
                self.parent_window,
                InfoBarIcon.INFORMATION,
                tr("Script cancelled."),
                run.script_name,
                duration=6000,
            )
            return
        if run.success:
            if run.trigger is not None and not app_settings.get(
                AppSettings.script_notify_automatic_success
            ):
                return
            notify(
                self.parent_window,
                InfoBarIcon.SUCCESS,
                tr("Script completed"),
                run.script_name,
                duration=6000,
            )
        else:
            notify(
                self.parent_window,
                InfoBarIcon.ERROR,
                tr("Script failed"),
                f"{run.script_name}\n{run.reason}",
                duration=-1,
            )

    def _read_history[T](self, read: Callable[[], T], show: Callable[[T], None]):
        def read_in_background():
            try:
                result = read()
            except (OSError, ValueError, DatabaseError) as error:
                logger.error("Script history read failed error_type={}", type(error).__name__)
                self._history_error.emit(
                    tr("Could not load script history: {error}", error=str(error))
                )
            else:
                self._history_ready.emit(show, result)

        QThreadPool.globalInstance().start(read_in_background)

    @Slot(object, object)
    def _display_history_result(self, show: Callable, result):
        show(result)

    def show_history(self):
        self._read_history(self.store.history_summaries, self._display_history)

    def _display_history(self, history: list[tuple[int, RunRecord]]):
        def open_run(row: int, parent: QWidget):
            def show(run: RunRecord | None):
                if run is not None and isValid(parent) and parent.isVisible():
                    details = ScriptRunDetails(
                        run.script_name,
                        parent,
                        logs_root=self.store.path / "Logs",
                        action=self._find_script(run.script_id),
                    )
                    details.show_result(run)
                    details.show()

            self._read_history(partial(self.store.history_details, history[row][0]), show)

        names = {script.id: script.name for script in self.config.scripts}
        name_counts = Counter(names.values())
        legacy_ids = {
            name: script_id for script_id, name in names.items() if name_counts[name] == 1
        }
        groups = []
        for _, run in history:
            script_id = run.script_id or legacy_ids.get(run.script_name)
            key = script_id or f"legacy:{run.script_name}"
            groups.append((key, names.get(key, run.script_name)))

        ExecutionHistoryDialog(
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
                    tr(ScriptPresentation.TRIGGER_NAMES[run.trigger])
                    if run.trigger
                    else tr("Manually"),
                    tr("{seconds:.2f} s", seconds=run.duration),
                    tr("Cancelled")
                    if run.cancelled
                    else tr("Script completed")
                    if run.success
                    else run.reason,
                    str(run.code) if run.code is not None else "",
                )
                for _, run in history
            ],
            groups=groups,
            open_row=open_run,
        ).exec()

    def _show_latest(self, script_id: str):
        script = self._find_script(script_id)
        if script is None:
            return
        script_name = script.name
        unique_name = sum(item.name == script_name for item in self.config.scripts) == 1

        def read():
            summaries = self.store.history_summaries()
            row = next((row for row, run in summaries if run.script_id == script_id), None)
            if row is None and unique_name:
                row = next(
                    (
                        row
                        for row, run in summaries
                        if not run.script_id and run.script_name == script_name
                    ),
                    None,
                )
            return self.store.history_details(row) if row is not None else None

        def show(run):
            if run is None:
                self._warn(tr("This script has no recorded executions."))
                return
            details = ScriptRunDetails(
                run.script_name,
                self.parent_window,
                logs_root=self.store.path / "Logs",
                action=self._find_script(run.script_id),
            )
            details.show_result(run)
            details.show()

        self._read_history(read, show)

    def _export_script(self, script_id: str):
        if not self._reload() or (script := self._find_script(script_id)) is None:
            return
        if not confirm_operation(
            self.view.window(),
            tr("Export script"),
            tr("The file includes any command and variable values used by this script."),
            tr("Export"),
            [ConfirmationSection(tr("Script"), [script.name])],
        ):
            return
        path, _ = QFileDialog.getSaveFileName(
            self.view.window(), tr("Export script"), "", f"Snappy (*{bundle.SUFFIX})"
        )
        if path:
            destination = Path(path)
            if destination.suffix.lower() != bundle.SUFFIX:
                destination = destination.with_name(destination.name + bundle.SUFFIX)
                if destination.exists() and not confirm_operation(
                    self.view.window(),
                    tr("Export script"),
                    tr("Replace the existing file?"),
                    tr("Replace"),
                    [ConfirmationSection(tr("Files"), [destination])],
                ):
                    return
            try:
                bundle.export_script(destination, self.config, script)
                logger.info("Exported script bundle script_id={}", script.id)
                log_action(ActionCategory.SCRIPTS, ActionType.SCRIPT_EXPORTED, script.name)
            except _CONFIG_ERRORS as error:
                logger.error(
                    "Script bundle export failed script_id={} error_type={}",
                    script.id,
                    type(error).__name__,
                )
                self._error(str(error))

    def _import_script(self):
        if not self._reload():
            return
        path, _ = QFileDialog.getOpenFileName(
            self.view.window(), tr("Import script"), "", f"Snappy (*{bundle.SUFFIX})"
        )
        if not path:
            return
        catalogue = self.dashboard.snap_catalogue
        expected = self.config
        self.dashboard.run_heavy_operation(
            tr("Import script"),
            tr("Checking script compatibility…"),
            partial(bundle.import_script, Path(path), expected, catalogue),
            update_dashboard=False,
            on_result=lambda config: self._confirm_import(config, expected),
        )

    def _confirm_import(self, config: ScriptConfiguration, expected: ScriptConfiguration):
        script = config.scripts[-1]
        if confirm_operation(
            self.view.window(),
            tr("Import script"),
            tr("Import the script and its required commands and variables?")
            if script.trigger is None
            else tr(
                "Import the script and its dependencies? The automatic trigger will be disabled."
            ),
            tr("Import"),
            [ConfirmationSection(tr("Script"), [script.name])],
        ):
            if self._save(config, expected=expected, imported_script_id=script.id):
                logger.info("Imported script bundle script_id={}", script.id)

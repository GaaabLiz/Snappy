"""Match script events, execute actions, and report script outcomes independently."""

from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import TypeVar

from loguru import logger
from pylizlib.core.os.snap import Snapshot, SnapshotCatalogue
from pylizlib.core.os.snap.storage.coordination import catalogue_access
from PySide6.QtCore import QObject, Signal

from snappy.application.i18n import tr
from snappy.domain.scripts import (
    CreateBackup,
    ReplacementTarget,
    ReplaceText,
    RunCommands,
    RunRecord,
    Script,
    ScriptConfiguration,
    ScriptEvent,
    Trigger,
)
from snappy.model.history import log_script_execution
from snappy.model.script_management.actions import (
    CommandCancelled,
    CommandError,
    CommandTimeout,
    ShellRunner,
    create_backup,
    replace_text,
)
from snappy.model.script_management.run_logs import capture_logs, capture_streams
from snappy.model.script_management.storage import ScriptStore

Result = TypeVar("Result")


class ScriptService(QObject):
    """Run explicit actions and report them to Snappy on the GUI thread."""

    output = Signal(str)
    command_update = Signal(str, object)
    finished = Signal(object)
    warning = Signal(str)
    activity_changed = Signal(int)

    def __init__(self, store: ScriptStore, *, application_path: Path | None = None):
        super().__init__()
        self.store = store
        self.application_path = application_path
        self.shell = ShellRunner()
        self._active_runs = 0
        self._activity_lock = Lock()

    def _change_active_runs(self, change: int) -> None:
        with self._activity_lock:
            self._active_runs += change
            self.activity_changed.emit(self._active_runs)

    def perform(
        self,
        catalogue: SnapshotCatalogue,
        event: ScriptEvent,
        operation: Callable[[], Result],
    ) -> Result:
        """Run the primary operation, followed by its matching built-in actions."""
        try:
            config = self.store.load()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            logger.error(
                "Script trigger configuration load failed error_type={}", type(error).__name__
            )
            self.warning.emit(
                tr("The operation will run without scripts. Check the script configuration.")
            )
            return operation()

        candidates = tuple(script for script in config.scripts if script.matches_target(event))
        logger.debug(
            "Script trigger received trigger={} snapshot_id={} candidates={}",
            event.trigger,
            event.snapshot_id,
            len(candidates),
        )
        if not candidates:
            return operation()
        duplicating = event.trigger == Trigger.SNAPSHOT_DUPLICATED
        runs: list[RunRecord] = []
        with catalogue_access(catalogue.path_catalogue):
            try:
                config = self.store.load()
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                logger.error(
                    "Script trigger configuration reload failed error_type={}", type(error).__name__
                )
                self.warning.emit(
                    tr("The operation will run without scripts. Check the script configuration.")
                )
                return operation()
            candidates = tuple(script for script in config.scripts if script.matches_target(event))
            if not candidates:
                return operation()
            needs_tags = any(script.snapshot_tags for script in candidates)
            deleting_snapshot = event.trigger == Trigger.SNAPSHOT_DELETED
            deleting_backup = event.trigger == Trigger.BACKUP_DELETED
            missing_backup_snapshot = False
            if needs_tags and (deleting_snapshot or deleting_backup):
                tags = self._snapshot_tags(catalogue, event)
                if tags is not None:
                    event = replace(event, tags=tags)
                elif deleting_backup:
                    missing_backup_snapshot = True
                    event = replace(event, tags=())
            captured_duplicate = duplicating and event.snapshot_id == event.source_snapshot_id
            previous_ids = self._catalogue_ids(catalogue) if captured_duplicate else None
            result = operation()
            if duplicating:
                duplicate = (
                    result
                    if isinstance(result, Snapshot)
                    else self._find_duplicate(catalogue, previous_ids)
                )
                if duplicate is None:
                    self.warning.emit(
                        tr("The snapshot was duplicated, but scripts could not identify the copy.")
                    )
                    return result
                event = replace(
                    event,
                    snapshot_id=duplicate.id,
                    snapshot_name=duplicate.name,
                    tags=tuple(duplicate.tags),
                )
            elif needs_tags and not (deleting_snapshot or deleting_backup):
                tags = self._snapshot_tags(catalogue, event)
                if tags is not None:
                    event = replace(event, tags=tags)
            if event.trigger == Trigger.BACKUP_CREATED and isinstance(result, Path):
                event = replace(event, archive=result)
            for script in candidates:
                matched = script.matches(event)
                logger.debug("Script trigger match script_id={} matched={}", script.id, matched)
                if matched:
                    runs.append(self.run(catalogue, config, script, event, record=False))
        for run in runs:
            self._record_run(run)
        failed = [run.script_name for run in runs if not run.success]
        if missing_backup_snapshot:
            logger.warning("Cannot evaluate tag filters snapshot_id={}", event.snapshot_id)
            self.warning.emit(
                tr(
                    "The backup was deleted. Scripts filtered by tags were skipped because the "
                    "snapshot is unavailable in the catalogue."
                )
            )
        if failed:
            self.warning.emit(
                tr(
                    "The operation succeeded, but these scripts failed: {names}",
                    names=", ".join(failed),
                )
            )
        return result

    @staticmethod
    def _catalogue_ids(catalogue: SnapshotCatalogue) -> set[str] | None:
        try:
            return {snapshot.id for snapshot in catalogue.get_all()}
        except (OSError, ValueError):
            logger.exception("Could not read the catalogue before duplicating a snapshot")
            return None

    @staticmethod
    def _find_duplicate(
        catalogue: SnapshotCatalogue, previous_ids: set[str] | None
    ) -> Snapshot | None:
        # The library's captured duplication API does not return the new snapshot.
        if previous_ids is None:
            return None
        try:
            created = [
                snapshot for snapshot in catalogue.get_all() if snapshot.id not in previous_ids
            ]
        except (OSError, ValueError):
            logger.exception("Could not identify the duplicated snapshot")
            return None
        return created[0] if len(created) == 1 else None

    @staticmethod
    def _snapshot_tags(catalogue: SnapshotCatalogue, event: ScriptEvent) -> tuple[str, ...] | None:
        if not event.snapshot_id:
            return None
        try:
            snapshot = catalogue.get_by_id(event.snapshot_id)
        except (OSError, ValueError):
            logger.exception("Could not read snapshot tags for scripts")
            return None
        return tuple(snapshot.tags) if snapshot else None

    def run(
        self,
        catalogue: SnapshotCatalogue,
        config: ScriptConfiguration,
        script: Script,
        event: ScriptEvent | None = None,
        *,
        confirmed_paths: tuple[Path, ...] | None = None,
        confirmed_targets: tuple[ReplacementTarget, ...] | None = None,
        record: bool = True,
        announce_finished: bool = True,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> RunRecord:
        """Track and execute one script, including event-triggered executions."""
        self._change_active_runs(1)
        try:
            return self._run(
                catalogue,
                config,
                script,
                event,
                confirmed_paths=confirmed_paths,
                confirmed_targets=confirmed_targets,
                record=record,
                announce_finished=announce_finished,
                is_cancelled=is_cancelled,
            )
        finally:
            self._change_active_runs(-1)

    def _run(
        self,
        catalogue: SnapshotCatalogue,
        config: ScriptConfiguration,
        script: Script,
        event: ScriptEvent | None = None,
        *,
        confirmed_paths: tuple[Path, ...] | None = None,
        confirmed_targets: tuple[ReplacementTarget, ...] | None = None,
        record: bool = True,
        announce_finished: bool = True,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> RunRecord:
        """Execute one script using the already selected config and trigger parameters."""
        started = monotonic()
        now = datetime.now().astimezone()
        date = now.isoformat(timespec="seconds")
        reason = ""
        cancelled = False
        code = None
        action = script.action
        output: list[str] = []
        output_size = 0
        output_truncated = False
        command_details: list[str] = []
        shells: list[str] = []
        log_id = ""
        command_runs = []
        if isinstance(action, RunCommands):
            definitions = {command.id: command for command in config.commands}
            command_runs = [
                (
                    definitions[key].name,
                    definitions[key].executable,
                    "pending",
                    definitions[key].output_encoding,
                )
                for key in action.command_ids
                if key in definitions
            ]

        def update_command(index, state):
            name, executable, _, encoding = command_runs[index]
            command_runs[index] = (name, executable, state, encoding)
            logger.debug(
                "Script command changed state run_id={} index={} state={}", log_id, index, state
            )
            self.command_update.emit(log_id, tuple(command_runs))

        working_directory = ""
        target = ""
        recovery_paths: list[Path] = []
        action_name = (
            "Replace text in a file"
            if isinstance(action, ReplaceText)
            else "Create snapshot backup"
            if isinstance(action, CreateBackup)
            else "Shell commands"
        )

        def capture(chunk: str):
            nonlocal output_size, output_truncated
            remaining = 1_000_000 - output_size
            output_truncated |= len(chunk) > remaining
            if remaining:
                captured = chunk[:remaining]
                output.append(captured)
                output_size += len(captured)
                self.output.emit(captured)

        try:
            with ExitStack() as logs:
                log_id, streams = logs.enter_context(capture_logs(self.store.path / "Logs"))
                logger.info(
                    "Script execution started script_id={} run_id={} action={} trigger={}",
                    script.id,
                    log_id,
                    action_name,
                    script.trigger,
                )
                if script.trigger is not None and not script.enabled:
                    raise ValueError(tr("This script is disabled."))
                if script.trigger is None and event is not None:
                    raise ValueError(tr("This script is configured for manual execution."))
                if script.trigger is not None and (event is None or not script.matches(event)):
                    raise ValueError(tr("This script requires its configured trigger."))
                if not script.applies_to_catalogue(catalogue.path_catalogue):
                    raise ValueError(tr("This script is configured for a different catalogue."))
                if isinstance(action, ReplaceText):
                    target = action.path
                    roots = (
                        catalogue.path_catalogue,
                        catalogue.settings.backup_path,
                        self.application_path,
                        self.store.config_path,
                        self.store.path / "history.db",
                    )
                    paths = replace_text(
                        action,
                        event,
                        catalogue=catalogue,
                        protected=tuple(path for path in roots if path is not None),
                        confirmed_paths=confirmed_paths,
                        confirmed_targets=confirmed_targets,
                        recovery_paths=recovery_paths,
                    )
                    target = "\n".join(map(str, paths))
                elif isinstance(action, CreateBackup):
                    target = action.snapshot_id or (event.snapshot_id if event else "") or ""
                    create_backup(catalogue, action, event)
                else:
                    if event is not None:
                        raise ValueError(tr("Shell scripts can only run manually."))
                    commands = {command.id: command for command in config.commands}
                    variables = {variable.key: variable.value for variable in config.variables}
                    directory = (
                        Path(action.working_directory)
                        if action.working_directory
                        else self.store.path
                    )
                    working_directory = str(directory)
                    self.store.path.mkdir(parents=True, exist_ok=True)
                    for index, command_id in enumerate(action.command_ids):
                        if is_cancelled is not None and is_cancelled():
                            raise CommandCancelled(tr("Script cancelled."))
                        command = commands[command_id]
                        command_details.append(f"{command.name} · {command.executable}")
                        shell = command.executable
                        if shell not in shells:
                            shells.append(shell)
                        command_dir = self.store.path / "Logs" / log_id / str(index)
                        command_dir.mkdir()
                        with capture_streams(command_dir) as command_streams:

                            def capture_stream(name, buffer):
                                streams[name].write(buffer)
                                command_streams[name].write(buffer)

                            update_command(index, "running")
                            try:
                                self.shell.run(
                                    command,
                                    variables,
                                    directory,
                                    capture,
                                    stream_output=capture_stream,
                                    is_cancelled=is_cancelled,
                                )
                            except CommandCancelled:
                                update_command(index, "cancelled")
                                raise
                            except CommandTimeout:
                                update_command(index, "timeout")
                                raise
                            except Exception:
                                update_command(index, "failed")
                                raise
                            else:
                                update_command(index, "completed")
                    code = 0
        except CommandCancelled as error:
            reason, cancelled = str(error), True
        except CommandTimeout as error:
            logger.warning("Script command timed out script_id={} run_id={}", script.id, log_id)
            reason, code = str(error), error.code
        except CommandError as error:
            logger.error(
                "Script command failed script_id={} run_id={} exit_code={}",
                script.id,
                log_id,
                error.code,
            )
            reason, code = str(error), error.code
        except Exception as error:
            logger.error(
                "Script action failed script_id={} run_id={} error_type={}",
                script.id,
                log_id,
                type(error).__name__,
            )
            reason = str(error) or type(error).__name__
        run = RunRecord(
            date,
            script.name,
            script.trigger,
            monotonic() - started,
            not reason,
            code,
            reason,
            output="".join(output),
            action=action_name,
            catalogue=str(catalogue.path_catalogue),
            snapshot=(event.snapshot_name or event.snapshot_id or "") if event else "",
            working_directory=working_directory,
            commands=tuple(command_details),
            target=target,
            output_truncated=output_truncated,
            recovery_paths=tuple(map(str, recovery_paths)),
            script_id=script.id,
            cancelled=cancelled,
            log_id=log_id,
            timezone=now.tzname() or "",
            command_count=len(action.command_ids) if isinstance(action, RunCommands) else 0,
            shells=tuple(shells),
            command_runs=tuple(
                (name, executable, "cancelled" if state == "pending" else state, encoding)
                for name, executable, state, encoding in command_runs
            ),
        )
        logger.info(
            "Script execution ended script_id={} run_id={} success={} cancelled={} "
            "duration_s={:.3f} preview_truncated={}",
            script.id,
            log_id,
            run.success,
            run.cancelled,
            run.duration,
            output_truncated,
        )
        if record:
            self._record_run(run, announce_finished=announce_finished)
        return run

    def _record_run(self, run: RunRecord, *, announce_finished: bool = True):
        try:
            self.store.record(run)
        except Exception as error:
            logger.error(
                "Script history write failed script_id={} run_id={} error_type={}",
                run.script_id,
                run.log_id,
                type(error).__name__,
            )
            self.warning.emit(tr("The script ran, but its history could not be saved."))
        log_script_execution(run)
        if announce_finished:
            self.finished.emit(run)


def with_script_event(
    service: ScriptService | None,
    catalogue: SnapshotCatalogue,
    event: ScriptEvent,
    operation: Callable[[], Result],
) -> Callable[[], Result]:
    if service is None:
        return operation
    return lambda: service.perform(catalogue, event, operation)

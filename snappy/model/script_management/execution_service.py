"""Coordinate captured CLI executions, working directories and local history."""

from dataclasses import replace
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
from threading import Event

from pylizlib.core.log.run_logs import RunLogStore
from pylizlib.core.os.paths.safety import assert_no_link_components
from pylizlib.qt.processes import CommandCancelled, CommandError, CommandResult
from PySide6.QtCore import QObject, QRunnable, Qt, Signal

from snappy.domain import script_definitions as d
from snappy.model.script_management.catalogue_access import (
    CatalogueActionCancelled,
    run_catalogue_action,
)
from snappy.model.script_management.catalogue_associations import run_associated_action
from snappy.model.script_management.catalogue_backup import (
    CatalogueBackupHandler,
    ScriptBackupResult,
)
from snappy.model.script_management.event_capture import (
    capture_catalogue_snapshot,
)
from snappy.model.script_management.event_capture import (
    verify_event_snapshot as verify_captured_snapshot,
)
from snappy.model.script_management.execution_deferred_publication import DeferredPublication
from snappy.model.script_management.execution_directory import select_working_directory
from snappy.model.script_management.execution_file_action import (
    FileActionCancelled,
    FileActionHandler,
    FileActionResult,
)
from snappy.model.script_management.execution_file_target import resolve_file_target
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_local_copy import (
    LocalBackupResult,
    LocalReplacementResult,
    run_local_backup,
    run_local_replacement,
)
from snappy.model.script_management.execution_output import (
    FileBackedText,
    command_output_encoding,
)
from snappy.model.script_management.execution_pool import ExecutionPool
from snappy.model.script_management.execution_publication import ExecutionPublications
from snappy.model.script_management.execution_shell import ShellActionHandler
from snappy.model.script_management.execution_snapshot import PreparedExecution
from snappy.model.script_management.execution_zip import ZipExtractionResult, run_zip_extraction
from snappy.model.script_management.node_data import resolve_action


class _WorkerSignals(QObject):
    completed = Signal(str, str, object, object)


class _Worker(QRunnable):
    def __init__(self, run_id, phase, callback):
        super().__init__()
        self.run_id = run_id
        self.phase = phase
        self.callback = callback
        self.signals = _WorkerSignals()

    def run(self):
        try:
            result = self.callback()
        except Exception as error:
            self.signals.completed.emit(self.run_id, self.phase, None, error)
        else:
            self.signals.completed.emit(self.run_id, self.phase, result, None)


class ExecutionService(QObject):
    """Run captured commands without filesystem work on the GUI thread.

    Signals identify each run and action. Initial directory/history work and
    final history publication run in workers. ``start_failed`` reports an
    initialization error; ``history_error`` reports a final recording error.
    An optional snapshot association scope receives the target and the captured
    event context, and must coordinate access for the entire file action.
    """

    output = Signal(str, str, str)
    terminal_requested = Signal(str, str, object)
    catalogue_update = Signal(str, str, object)
    input_requested = Signal(str, object)
    alert_requested = Signal(str, object, str)
    interaction_closed = Signal(str)
    phase_changed = Signal()
    stopping = Signal(str)
    finished = Signal(str, object)
    start_failed = Signal(str, str)
    history_error = Signal(str, str)

    def __init__(
        self,
        history: ExecutionHistory,
        execution_root: Path,
        *,
        protected: tuple[Path, ...] = (),
        max_threads: int = 4,
        association_scope=None,
        resolve_catalogue=None,
        current_catalogue=None,
        verify_event_snapshot=None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.history = history
        self.execution_root = Path(execution_root)
        self.protected = protected
        self.association_scope = association_scope
        self.resolve_catalogue = resolve_catalogue
        self.current_catalogue = current_catalogue
        self.install_snapshot = None
        self.verify_event_snapshot = verify_event_snapshot or verify_captured_snapshot
        self.logs = RunLogStore(history.path.parent / "logs")
        self.storage_paths = (
            self.history.path,
            self.history.locks,
            self.logs.root,
            self.history.path.parent / "publication_intents",
        )
        self.pool = ExecutionPool(max_threads=max_threads, parent=self)
        self.pool.finished.connect(self._segment_finished)
        self._runs = {}
        self._blocked_scripts = set()
        self._workers = {}

    def _submit(self, run_id, phase, callback):
        worker = _Worker(run_id, phase, callback)
        worker.signals.completed.connect(self._worker_finished, Qt.ConnectionType.QueuedConnection)
        self._workers[(run_id, phase)] = worker
        self.pool.pool.start(worker)

    def start(self, prepared: PreparedExecution, *, confirmed_targets: dict | None = None) -> str:
        """Queue preparation and return the run ID immediately."""
        run_id = prepared.execution.id
        confirmed_targets = dict(confirmed_targets or {})
        if run_id in self._runs:
            raise ValueError("Execution is already active")
        if prepared.execution.script.id in self._blocked_scripts:
            raise ValueError("The script is being removed")
        actions = [node for node in prepared.execution.script.nodes if isinstance(node, d.Action)]
        supported = (
            d.RunCommand,
            d.ReplaceText,
            d.ReplaceRegex,
            d.SetIni,
            d.SetJson,
            d.CreateBackup,
            d.ExtractZip,
            d.ReplaceLocalEntry,
            d.ShowAlert,
            d.InstallSnapshot,
        )
        if not actions or any(not isinstance(node, supported) for node in actions):
            raise ValueError("The execution contains unsupported actions")
        self._runs[run_id] = {
            "stop": Event(),
            "phase": "preparing",
            "confirmed_targets": confirmed_targets,
            "script_id": prepared.execution.script.id,
            "current_catalogue": self.current_catalogue,
        }

        def prepare():
            directory = select_working_directory(
                prepared,
                self.execution_root,
                protected=(*self.protected, *self.storage_paths),
            )
            captured = replace(
                prepared,
                execution=replace(prepared.execution, working_directory=str(directory.path)),
            )
            assert_no_link_components(self.logs.root)
            capture_context = self.logs.capture()
            capture = capture_context.__enter__()
            try:
                lease = self.history.begin(
                    captured.execution,
                    managed_directory=directory.managed,
                    log_identifier=capture.identifier,
                )
            except BaseException:
                capture_context.__exit__(None, None, None)
                raise
            return captured, directory, lease, capture_context, capture

        try:
            self._submit(run_id, "prepare", prepare)
        except BaseException:
            self._runs.pop(run_id, None)
            raise
        return run_id

    def _worker_finished(self, run_id, phase, result, error):
        self._workers.pop((run_id, phase), None)
        if phase == "resolve_alert":
            state = self._runs[run_id]
            if state["stop"].is_set():
                self._advance(run_id)
            elif error is not None:
                self._complete_interaction(run_id, error=error)
            elif not result.message.strip():
                self._complete_interaction(run_id, error=ValueError("The alert message is empty"))
            else:
                state["phase"] = "showing_alert"
                self.phase_changed.emit()
                self.alert_requested.emit(run_id, state["interaction"], result.message)
            return
        if phase == "install_record":
            state = self._runs[run_id]
            if state["stop"].is_set():
                self._advance(run_id)
            elif error is not None:
                self._complete_interaction(run_id, error=error)
            else:
                self._launch_installation(run_id)
            return
        if phase == "snapshot_input":
            state = self._runs[run_id]
            if state["stop"].is_set():
                self._advance(run_id)
            elif error is not None:
                self._complete_interaction(run_id, error=error)
            else:
                self._complete_interaction(run_id, value=result)
            return
        if phase == "prepare":
            if error is not None:
                self._runs.pop(run_id, None)
                self.start_failed.emit(run_id, type(error).__name__)
                return
            prepared, directory, lease, capture_context, capture = result
            state = self._runs[run_id]
            state["lease"] = lease
            state["capture_context"] = capture_context
            state["phase"] = "running"
            actions = [
                node
                for node in prepared.execution.script.nodes
                if isinstance(node, (d.Action, d.InputNode))
            ]
            values = {}
            linked_command_outputs = {
                part.node_id
                for binding in prepared.execution.script.field_bindings
                for part in binding.parts
                if isinstance(part, d.OutputReference) and part.output == "output"
            }
            outputs = {node.id: "" for node in actions}
            details = {node.id: "" for node in actions}
            truncated = {node.id: False for node in actions}
            indices = {node.id: index for index, node in enumerate(actions)}
            state["outputs"] = outputs
            state["details"] = details
            state["truncated"] = truncated

            def emit_output(node_id, text):
                remaining = max(0, 65536 - len(outputs[node_id]))
                outputs[node_id] += text[:remaining]
                truncated[node_id] |= len(text) > remaining
                self.output.emit(run_id, node_id, text)
                node = next(item for item in actions if item.id == node_id)
                lease.update_action(
                    d.ActionResult(
                        node.id, node.name, d.ActionStatus.RUNNING, output=outputs[node.id]
                    )
                )

            handler = ShellActionHandler(prepared, directory.path, output=emit_output)

            def run_action(action, task):
                def check_stop():
                    if task.is_cancelled:
                        raise FileActionCancelled("Script action cancelled")

                lease.update_action(
                    d.ActionResult(
                        action.id, action.name, d.ActionStatus.RUNNING, output=outputs[action.id]
                    )
                )
                handler.on_terminal = lambda session: self.terminal_requested.emit(
                    run_id, action.id, session
                )
                try:
                    action, snapshot_value = resolve_action(
                        prepared.execution.script, action, values, check_stop=check_stop
                    )
                    if isinstance(action, d.RunCommand):
                        output_reference = d.OutputReference(action.id, "output")
                        code_reference = d.OutputReference(action.id, "exit_code")
                        linked_output = action.id in linked_command_outputs
                        linked_text = (
                            FileBackedText(
                                self.logs.paths(capture.identifier, indices[action.id])["stdout"],
                                command_output_encoding(handler.commands[action.command_id]),
                            )
                            if linked_output
                            else None
                        )
                        with capture.open_command(indices[action.id]) as stream:
                            handler.stream_output = lambda node_id, name, data: stream(name, data)
                            try:
                                value = handler(action, task)
                            except CommandError as failure:
                                if failure.code is not None:
                                    values[code_reference] = failure.code
                                    if linked_text is not None:
                                        values[output_reference] = linked_text
                                raise
                        values[code_reference] = value.exit_code
                        if linked_text is not None:
                            values[output_reference] = linked_text
                    elif isinstance(action, d.ExtractZip):
                        value = run_zip_extraction(
                            action,
                            directory.path,
                            task,
                            protected=(*self.protected, *self.storage_paths),
                            locks=self.history.locks,
                        )
                    elif isinstance(action, d.ReplaceLocalEntry) or (
                        isinstance(action, d.CreateBackup)
                        and action.source is d.TargetSource.LOCAL_FOLDER
                    ):
                        operation_arguments = {
                            "locks": self.history.locks,
                            "protected": (
                                *self.protected,
                                *self.storage_paths,
                                directory.path / ".snappy-execution",
                            ),
                        }
                        if isinstance(action, d.ReplaceLocalEntry):
                            value = run_local_replacement(action, task, **operation_arguments)
                        else:
                            retained_original_entries = ()
                            catalogue = state["current_catalogue"]
                            if not action.include_previous_versions and catalogue is not None:
                                retained_originals = run_catalogue_action(
                                    catalogue,
                                    catalogue.list_retained_originals,
                                    is_cancelled=lambda: task.is_cancelled,
                                    on_update=lambda update: self.catalogue_update.emit(
                                        run_id, action.id, update
                                    ),
                                )
                                retained_original_entries = tuple(
                                    (record.retained_path, record.device, record.inode)
                                    for record in retained_originals
                                )
                            value = run_local_backup(
                                action,
                                task,
                                **operation_arguments,
                                retained_original_entries=retained_original_entries,
                            )
                    elif isinstance(action, d.CreateBackup):
                        if self.resolve_catalogue is None:
                            raise ValueError("Catalogue service is unavailable")
                        backup = CatalogueBackupHandler(
                            self.resolve_catalogue,
                            prepared.execution.context,
                            verify_event_snapshot=self.verify_event_snapshot,
                            retained_tree_locks=self.history.locks,
                            on_update=lambda update: self.catalogue_update.emit(
                                run_id, action.id, update
                            ),
                        )
                        value = (
                            backup(action, task, snapshot_value=snapshot_value)
                            if snapshot_value is not None
                            else backup(action, task)
                        )
                    else:
                        target = action.target
                        associated = (
                            target is not None and target.location is d.FileLocation.SNAPSHOT_FOLDER
                        )
                        publication = (
                            DeferredPublication(self.history, run_id, action.id)
                            if associated
                            else ExecutionPublications(self.history)
                        )
                        protected = (*self.protected, *self.storage_paths)
                        resolve_catalogue = self.resolve_catalogue
                        if associated and resolve_catalogue is not None:
                            catalogue_id = (
                                target.catalogue_id
                                if target.association_source
                                is d.AssociationSource.CONFIGURED_SNAPSHOT
                                else prepared.execution.context.catalogue_id
                                if prepared.execution.context is not None
                                else ""
                            )
                            selected_catalogue = resolve_catalogue(catalogue_id)
                            if selected_catalogue is None:
                                raise ValueError("The selected catalogue is unavailable")
                            protected = (*protected, selected_catalogue.path_catalogue)
                        association_scope = None
                        resolve_association = self.association_scope
                        if resolve_association is not None:

                            def association_scope(item):
                                return resolve_association(item, prepared.execution.context)

                        file_handler = FileActionHandler(
                            publication,
                            run_id,
                            directory.path,
                            protected=protected,
                            association_scope=association_scope,
                            confirmed_targets=state["confirmed_targets"],
                        )
                        try:
                            if associated and resolve_catalogue is not None:

                                def edit_associated(folder):
                                    relative = d.FileTarget(
                                        d.FileLocation.WORKING_DIRECTORY, target.path
                                    )
                                    with resolve_file_target(relative, folder) as path:
                                        local = replace(
                                            action,
                                            target=d.FileTarget(d.FileLocation.LOCAL, str(path)),
                                        )
                                        return file_handler(local, task)

                                def resolve_selected(identity):
                                    current = resolve_catalogue(identity)
                                    return current if current is selected_catalogue else None

                                value = run_associated_action(
                                    target,
                                    prepared.execution.context,
                                    resolve_selected,
                                    edit_associated,
                                    is_cancelled=lambda: task.is_cancelled,
                                    verify_event_snapshot=self.verify_event_snapshot,
                                    retained_tree_locks=self.history.locks,
                                    on_update=lambda update: self.catalogue_update.emit(
                                        run_id, action.id, update
                                    ),
                                )
                            else:
                                value = file_handler(action, task)
                        finally:
                            if isinstance(publication, DeferredPublication):
                                publication.flush()
                except (CommandCancelled, FileActionCancelled, CatalogueActionCancelled):
                    lease.update_action(
                        d.ActionResult(
                            action.id,
                            action.name,
                            d.ActionStatus.CANCELLED,
                            output=outputs[action.id],
                        )
                    )
                    raise
                except Exception as failure:
                    details[action.id] = str(failure)
                    if isinstance(failure, CommandError) and failure.code is not None:
                        details[action.id] += f" Exit code: {failure.code}"
                    lease.update_action(
                        d.ActionResult(
                            action.id,
                            action.name,
                            d.ActionStatus.FAILED,
                            detail=details[action.id],
                            output=outputs[action.id],
                        )
                    )
                    raise
                if isinstance(value, CommandResult):
                    details[action.id] = f"Exit code: {value.exit_code}"
                elif isinstance(value, ZipExtractionResult):
                    values[d.OutputReference(action.id, "directory")] = str(value.directory)
                    details[action.id] = f"Extracted to: {value.directory}"
                    if value.recovery_path:
                        details[action.id] += f"; previous versions: {value.recovery_path}"
                elif isinstance(value, LocalReplacementResult):
                    details[action.id] = f"Copied to: {value.path}"
                    if value.recovery_path:
                        details[action.id] += f"; previous version: {value.recovery_path}"
                elif isinstance(value, LocalBackupResult) and value.archive is None:
                    details[action.id] = (
                        f"Backup skipped because the folder does not exist: {value.source}"
                    )
                elif isinstance(value, (ScriptBackupResult, LocalBackupResult)):
                    values[d.OutputReference(action.id, "archive")] = str(value.archive)
                    details[action.id] = f"Backup archive: {value.archive}"
                elif isinstance(value, FileActionResult):
                    values[d.OutputReference(action.id, "path")] = str(value.path)
                    values[d.OutputReference(action.id, "changed")] = value.changed
                    details[action.id] = f"File: {value.path}"
                    if value.recovery_path:
                        details[action.id] += f"; recovery copy: {value.recovery_path}"
                    elif not value.changed:
                        details[action.id] += "; unchanged"
                if truncated[action.id]:
                    details[action.id] += " (output preview truncated; see logs)"
                status = (
                    d.ActionStatus.CANCELLED
                    if task.is_cancelled
                    and not isinstance(
                        value,
                        (
                            CommandResult,
                            FileActionResult,
                            ScriptBackupResult,
                            ZipExtractionResult,
                            LocalBackupResult,
                            LocalReplacementResult,
                        ),
                    )
                    else d.ActionStatus.COMPLETED
                )
                lease.update_action(
                    d.ActionResult(
                        action.id,
                        action.name,
                        status,
                        detail=details[action.id],
                        output=outputs[action.id],
                    )
                )
                return value

            try:
                state.update(
                    prepared=prepared,
                    run_action=run_action,
                    values=values,
                    segments=iter(
                        tuple(group)
                        for _, group in groupby(
                            actions,
                            key=lambda node: (
                                node.id
                                if isinstance(node, (d.InputNode, d.ShowAlert, d.InstallSnapshot))
                                else None
                            ),
                        )
                    ),
                    results={},
                    errors=False,
                )
                self._advance(run_id)
            except Exception as failure:
                state["phase"] = "aborting"
                state["start_error"] = type(failure).__name__

                def abort():
                    try:
                        lease.close()
                    finally:
                        capture_context.__exit__(None, None, None)

                self._submit(run_id, "abort", abort)
        elif phase == "abort":
            state = self._runs.pop(run_id)
            self.start_failed.emit(run_id, state["start_error"])
        else:
            state = self._runs.pop(run_id)
            if error is not None:
                state["lease"].close()
                self.history_error.emit(run_id, type(error).__name__)
            self.finished.emit(run_id, result if error is None else state["result"])

    def block_script(self, script_id: str) -> bool:
        """Prevent new starts while a confirmed script removal is published."""
        if script_id in self._blocked_scripts or self.active_ids(script_id):
            return False
        self._blocked_scripts.add(script_id)
        return True

    def unblock_script(self, script_id: str) -> None:
        """Release the temporary removal barrier after success or failure."""
        self._blocked_scripts.discard(script_id)

    def active_ids(self, script_id: str | None = None) -> tuple[str, ...]:
        """List preparing, running and finishing executions, optionally by script."""
        return tuple(
            run_id
            for run_id, state in self._runs.items()
            if script_id is None or state["script_id"] == script_id
        )

    def interaction_pending(self, run_id, node_id, phase):
        state = self._runs.get(run_id)
        return bool(
            state
            and state["phase"] == phase
            and not state["stop"].is_set()
            and state["interaction"].id == node_id
        )

    def script_name(self, run_id):
        return self._runs[run_id]["prepared"].execution.script.name

    def active_details(self) -> tuple[tuple[str, str, str], ...]:
        """Return run ID, script ID and phase for active execution views."""
        return tuple(
            (run_id, state["script_id"], "stopping" if state["stop"].is_set() else state["phase"])
            for run_id, state in self._runs.items()
        )

    def stop(self, run_id: str) -> bool:
        """Request Stop for one preparing, queued or running execution."""
        state = self._runs.get(run_id)
        if state is None or state["phase"] in ("finishing", "aborting") or state["stop"].is_set():
            return False
        state["stop"].set()
        self.stopping.emit(run_id)
        if state["phase"] == "running":
            self.pool.stop(run_id)
        elif state["phase"] in ("waiting_input", "showing_alert"):
            self.interaction_closed.emit(run_id)
            self._advance(run_id)
        return True

    def _advance(self, run_id):
        state = self._runs[run_id]
        prepared = state["prepared"]
        script = prepared.execution.script
        cancelled = state["stop"].is_set()
        halted = state["errors"] and script.stop_on_error
        segment = None if cancelled or halted else next(state["segments"], None)
        if segment is None:
            if cancelled:
                status = d.ExecutionStatus.CANCELLED
            elif halted:
                status = d.ExecutionStatus.FAILED
            elif state["errors"]:
                status = d.ExecutionStatus.COMPLETED_WITH_ERRORS
            else:
                status = d.ExecutionStatus.SUCCEEDED
            results = tuple(
                state["results"].get(
                    node.id,
                    d.ActionResult(
                        node.id,
                        node.name,
                        d.ActionStatus.CANCELLED if cancelled else d.ActionStatus.SKIPPED,
                    ),
                )
                for node in script.nodes
                if isinstance(node, (d.Action, d.InputNode))
            )
            self._finish(run_id, replace(prepared.execution, status=status, results=results))
            return
        node = segment[0]
        if isinstance(node, (d.InputNode, d.ShowAlert, d.InstallSnapshot)):
            state["interaction"] = node
            if isinstance(node, d.InputNode):
                state["phase"] = "waiting_input"
                self.phase_changed.emit()
                self.input_requested.emit(run_id, node)
            elif isinstance(node, d.InstallSnapshot):
                state["phase"] = "installing_snapshot"
                self.phase_changed.emit()

                self._submit(
                    run_id,
                    "install_record",
                    lambda: state["lease"].update_action(
                        d.ActionResult(node.id, node.name, d.ActionStatus.RUNNING)
                    ),
                )
            else:
                state["phase"] = "resolving_alert"
                self.phase_changed.emit()

                def resolve_alert():
                    def check_stop():
                        if state["stop"].is_set():
                            raise FileActionCancelled("Alert message resolution cancelled")

                    return resolve_action(script, node, state["values"], check_stop=check_stop)[0]

                self._submit(run_id, "resolve_alert", resolve_alert)
            return
        state["phase"] = "running"
        self.phase_changed.emit()
        partial = replace(
            prepared, execution=replace(prepared.execution, script=replace(script, nodes=segment))
        )
        self.pool.start(partial, state["run_action"])

    def _launch_installation(self, run_id):
        state = self._runs[run_id]
        node = state["interaction"]

        def finished(error=None, *, cancelled=False):
            if cancelled:
                state["stop"].set()
                self._advance(run_id)
            else:
                self._complete_interaction(run_id, error=error)

        if self.install_snapshot is None:
            finished(ValueError("Snapshot installation is unavailable"))
        else:
            try:
                self.install_snapshot(node, finished, lambda: not state["stop"].is_set())
            except Exception as error:
                finished(error)

    def _segment_finished(self, run_id, execution):
        state = self._runs[run_id]
        state["results"].update((result.node_id, result) for result in execution.results)
        state["errors"] |= execution.status in (
            d.ExecutionStatus.FAILED,
            d.ExecutionStatus.COMPLETED_WITH_ERRORS,
        )
        self._advance(run_id)

    def respond_to_input(self, run_id, node_id, value):
        state = self._runs.get(run_id)
        if state is None or state["phase"] != "waiting_input" or state["interaction"].id != node_id:
            return
        if state["interaction"].value_type is d.NodeValueType.SNAPSHOT:
            state["phase"] = "snapshot_input"
            catalogue_id, snapshot_id = value
            resolve_catalogue = self.resolve_catalogue

            def capture():
                catalogue = resolve_catalogue(catalogue_id) if resolve_catalogue else None
                if catalogue is None:
                    raise ValueError("The selected catalogue is unavailable")

                def read():
                    snapshot = catalogue.get_by_id(snapshot_id)
                    if (
                        snapshot is None
                        or resolve_catalogue is None
                        or resolve_catalogue(catalogue_id) is not catalogue
                    ):
                        raise ValueError("The selected snapshot is unavailable")
                    return d.SnapshotValue(
                        catalogue_id, capture_catalogue_snapshot(catalogue, snapshot)
                    )

                return run_catalogue_action(catalogue, read, is_cancelled=state["stop"].is_set)

            self._submit(run_id, "snapshot_input", capture)
        else:
            self._complete_interaction(run_id, value=value)

    def acknowledge_alert(self, run_id, node_id):
        state = self._runs.get(run_id)
        if state and state["phase"] == "showing_alert" and state["interaction"].id == node_id:
            self._complete_interaction(run_id)

    def _complete_interaction(self, run_id, *, value=None, error=None):
        state = self._runs[run_id]
        node = state["interaction"]
        status = d.ActionStatus.FAILED if error is not None else d.ActionStatus.COMPLETED
        if error is not None:
            state["details"][node.id] = str(error)
            state["errors"] = True
        elif isinstance(node, d.InputNode):
            state["values"][d.OutputReference(node.id, "value")] = value
        state["results"][node.id] = d.ActionResult(node.id, node.name, status)
        self._advance(run_id)

    def _finish(self, run_id: str, execution: d.Execution):
        state = self._runs[run_id]
        state["phase"] = "finishing"
        outputs, details, lease = state["outputs"], state["details"], state["lease"]
        for node_id, was_truncated in state["truncated"].items():
            if was_truncated and "output preview truncated" not in details[node_id]:
                details[node_id] += " (output preview truncated; see logs)"
        results = tuple(
            replace(
                item, output=outputs.get(item.node_id, ""), detail=details.get(item.node_id, "")
            )
            for item in execution.results
        )
        execution = replace(execution, finished_at=datetime.now(timezone.utc), results=results)
        state["result"] = execution

        def publish():
            try:
                lease.finish(execution)
            finally:
                state["capture_context"].__exit__(None, None, None)
            return execution

        self._submit(run_id, "finish", publish)

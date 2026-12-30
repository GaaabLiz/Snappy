"""Coordinate captured CLI executions, working directories and local history."""

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from threading import Event

from pylizlib.core.log.run_logs import RunLogStore
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions.files import (
    FileActionCancelled,
)
from snappy.core.scripts.events.capture import (
    verify_event_snapshot as verify_captured_snapshot,
)
from snappy.core.scripts.execution.contracts import (
    CommandExecutor,
    ExecutionObserver,
    ExecutionScheduler,
)
from snappy.core.scripts.execution.directory import select_working_directory
from snappy.core.scripts.execution.dispatch import ActionDispatcher
from snappy.core.scripts.execution.interaction import capture_snapshot_input
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.core.scripts.execution.resolution import resolve_action
from snappy.core.scripts.execution.scheduling import (
    INTERACTIONS,
    complete_execution,
    execution_segments,
    validate_actions,
)
from snappy.core.scripts.history.store import ExecutionHistory


class ExecutionEngine:
    """Own run transitions. Scheduler completions must be serialized on the owner thread."""

    def __init__(
        self,
        history: ExecutionHistory,
        execution_root: Path,
        *,
        protected: tuple[Path, ...] = (),
        scheduler: ExecutionScheduler,
        observer: ExecutionObserver,
        executor: CommandExecutor,
        association_scope=None,
        resolve_catalogue=None,
        current_catalogue=None,
        verify_event_snapshot=None,
    ):
        self.scheduler = scheduler
        self.observer = observer
        self.executor = executor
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
        self._runs = {}
        self._blocked_scripts = set()

    def start(self, prepared: PreparedExecution, *, confirmed_targets: dict | None = None) -> str:
        """Queue preparation and return the run ID immediately."""
        run_id = prepared.execution.id
        confirmed_targets = dict(confirmed_targets or {})
        if run_id in self._runs:
            raise ValueError("Execution is already active")
        if prepared.execution.script.id in self._blocked_scripts:
            raise ValueError("The script is being removed")
        validate_actions(prepared)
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
            self.scheduler.submit(run_id, "prepare", prepare)
        except BaseException:
            self._runs.pop(run_id, None)
            raise
        return run_id

    def worker_finished(self, run_id, phase, result, error):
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
                self.observer.phase_changed()
                self.observer.alert_requested(run_id, state["interaction"], result.message)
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
                self.observer.start_failed(run_id, type(error).__name__)
                return
            prepared, directory, lease, capture_context, capture = result
            state = self._runs[run_id]
            state["lease"] = lease
            state["capture_context"] = capture_context
            state["phase"] = "running"
            try:
                dispatcher = ActionDispatcher(
                    prepared,
                    directory,
                    lease,
                    capture,
                    executor=self.executor,
                    observer=self.observer,
                    history=self.history,
                    logs=self.logs,
                    protected=lambda: (*self.protected, *self.storage_paths),
                    catalogue=state["current_catalogue"],
                    confirmed_targets=state["confirmed_targets"],
                    resolve_catalogue=self.resolve_catalogue,
                    verify_event_snapshot=self.verify_event_snapshot,
                    association_scope=self.association_scope,
                )
                state.update(
                    outputs=dispatcher.outputs,
                    details=dispatcher.details,
                    truncated=dispatcher.truncated,
                    prepared=prepared,
                    run_action=dispatcher,
                    values=dispatcher.values,
                    segments=execution_segments(dispatcher.actions),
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

                self.scheduler.submit(run_id, "abort", abort)
        elif phase == "abort":
            state = self._runs.pop(run_id)
            self.observer.start_failed(run_id, state["start_error"])
        else:
            state = self._runs.pop(run_id)
            if error is not None:
                state["lease"].close()
                self.observer.history_error(run_id, type(error).__name__)
            self.observer.finished(run_id, result if error is None else state["result"])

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
        self.observer.stopping(run_id)
        if state["phase"] == "running":
            self.scheduler.stop(run_id)
        elif state["phase"] in ("waiting_input", "showing_alert"):
            self.observer.interaction_closed(run_id)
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
            self._finish(
                run_id,
                complete_execution(
                    prepared.execution,
                    state["results"],
                    cancelled=cancelled,
                    errors=state["errors"],
                ),
            )
            return
        node = segment[0]
        if isinstance(node, INTERACTIONS):
            state["interaction"] = node
            if isinstance(node, d.InputNode):
                state["phase"] = "waiting_input"
                self.observer.phase_changed()
                self.observer.input_requested(run_id, node)
            elif isinstance(node, d.InstallSnapshot):
                state["phase"] = "installing_snapshot"
                self.observer.phase_changed()

                self.scheduler.submit(
                    run_id,
                    "install_record",
                    lambda: state["lease"].update_action(
                        d.ActionResult(node.id, node.name, d.ActionStatus.RUNNING)
                    ),
                )
            else:
                state["phase"] = "resolving_alert"
                self.observer.phase_changed()

                def resolve_alert():
                    def check_stop():
                        if state["stop"].is_set():
                            raise FileActionCancelled("Alert message resolution cancelled")

                    return resolve_action(script, node, state["values"], check_stop=check_stop)[0]

                self.scheduler.submit(run_id, "resolve_alert", resolve_alert)
            return
        state["phase"] = "running"
        self.observer.phase_changed()
        partial = replace(
            prepared, execution=replace(prepared.execution, script=replace(script, nodes=segment))
        )
        self.scheduler.start(partial, state["run_action"])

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
                execution = state["prepared"].execution
                chain = execution.context.script_chain if execution.context is not None else ()
                self.install_snapshot(
                    node,
                    finished,
                    lambda: not state["stop"].is_set(),
                    (*chain, execution.script.id),
                )
            except Exception as error:
                finished(error)

    def segment_finished(self, run_id, execution):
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
                return capture_snapshot_input(
                    catalogue_id, snapshot_id, resolve_catalogue, state["stop"].is_set
                )

            self.scheduler.submit(run_id, "snapshot_input", capture)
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

        self.scheduler.submit(run_id, "finish", publish)

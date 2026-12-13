"""Coordinate captured CLI executions, working directories and local history."""

import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from pylizlib.qt.processes import CommandCancelled, CommandResult
from PySide6.QtCore import QObject, Signal

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_directory import select_working_directory
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_pool import ExecutionPool
from snappy.model.script_management.execution_shell import ShellActionHandler
from snappy.model.script_management.execution_snapshot import PreparedExecution


class ExecutionService(QObject):
    """Start captured command sequences and persist each run independently.

    Signals identify the run and node. The terminal signal carries the session
    supplied by PylizLib; a GUI can connect to it on its own thread. The service
    is independent of the production page and does not access a catalogue.
    """

    output = Signal(str, str, str)
    terminal_requested = Signal(str, str, object)
    finished = Signal(str, object)
    history_error = Signal(str, str)

    def __init__(
        self,
        history: ExecutionHistory,
        execution_root: Path,
        *,
        protected: tuple[Path, ...] = (),
        max_threads: int = 4,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.history = history
        self.execution_root = Path(execution_root)
        self.protected = protected
        self.pool = ExecutionPool(max_threads=max_threads, parent=self)
        self.pool.finished.connect(self._finish)
        self._runs = {}

    def start(self, prepared: PreparedExecution) -> str:
        """Persist the run and queue its command actions on the worker pool."""
        run_id = prepared.execution.id
        if run_id in self._runs:
            raise ValueError("Execution is already active")
        actions = [node for node in prepared.execution.script.nodes if isinstance(node, d.Action)]
        if not actions or any(not isinstance(node, d.RunCommand) for node in actions):
            raise ValueError("Only command actions are available")
        directory = select_working_directory(
            prepared, self.execution_root, protected=self.protected
        )
        prepared = replace(
            prepared, execution=replace(prepared.execution, working_directory=str(directory.path))
        )
        lease = self.history.begin(prepared.execution, managed_directory=directory.managed)
        outputs = {node.id: "" for node in actions}
        details = {node.id: "" for node in actions}

        def emit_output(node_id, text):
            outputs[node_id] += text
            self.output.emit(run_id, node_id, text)
            node = next(item for item in actions if item.id == node_id)
            lease.update_action(
                d.ActionResult(node.id, node.name, d.ActionStatus.RUNNING, output=outputs[node.id])
            )

        handler = ShellActionHandler(prepared, directory.path, output=emit_output)

        def run_action(action, task):
            lease.update_action(
                d.ActionResult(
                    action.id, action.name, d.ActionStatus.RUNNING, output=outputs[action.id]
                )
            )
            handler.on_terminal = lambda session: self.terminal_requested.emit(
                run_id, action.id, session
            )
            try:
                value = handler(action, task)
            except CommandCancelled:
                lease.update_action(
                    d.ActionResult(
                        action.id, action.name, d.ActionStatus.CANCELLED, output=outputs[action.id]
                    )
                )
                raise
            except Exception as error:
                details[action.id] = str(error)
                lease.update_action(
                    d.ActionResult(
                        action.id,
                        action.name,
                        d.ActionStatus.FAILED,
                        detail=str(error),
                        output=outputs[action.id],
                    )
                )
                raise
            if hasattr(value, "exit_code"):
                details[action.id] = f"Exit code: {value.exit_code}"
            lease.update_action(
                d.ActionResult(
                    action.id,
                    action.name,
                    d.ActionStatus.CANCELLED
                    if task.is_cancelled and not isinstance(value, CommandResult)
                    else d.ActionStatus.COMPLETED,
                    detail=details[action.id],
                    output=outputs[action.id],
                )
            )
            return value

        self._runs[run_id] = (lease, outputs, details)
        try:
            return self.pool.start(prepared, run_action)
        except BaseException:
            self._runs.pop(run_id, None)
            lease.close()
            raise

    def stop(self, run_id: str) -> bool:
        """Request Stop for one queued or running execution."""
        return self.pool.stop(run_id)

    def _finish(self, run_id: str, execution: d.Execution):
        lease, outputs, details = self._runs.pop(run_id)
        results = tuple(
            replace(
                result,
                output=outputs.get(result.node_id, ""),
                detail=details.get(result.node_id, ""),
            )
            for result in execution.results
        )
        execution = replace(execution, finished_at=datetime.now(timezone.utc), results=results)
        try:
            lease.finish(execution)
        except (OSError, ValueError, sqlite3.Error) as error:
            lease.close()
            self.history_error.emit(run_id, type(error).__name__)
        self.finished.emit(run_id, execution)

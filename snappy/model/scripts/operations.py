"""Build a PylizLib operation for one captured script execution.

Each action becomes a PylizLib task identified by the saved node ID. The
execution service supplies handlers for commands, output, and history; this
module only builds and summarizes the ordered operation.
"""

from collections.abc import Callable
from dataclasses import replace

from pylizlib.qt.handler.operation_core import Operation, Task
from pylizlib.qt.handler.operation_domain import OperationInfo, OperationStatus
from pylizlib.qt.processes import CommandCancelled as QtCancelled
from pylizlib.qt.processes import CommandResult as QtResult

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions.archives import ZipExtractionResult
from snappy.core.scripts.actions.files import (
    FileActionCancelled,
    FileActionResult,
)
from snappy.core.scripts.actions.local_copy import (
    LocalBackupResult,
    LocalReplacementResult,
)
from snappy.core.scripts.catalogue.access import CatalogueActionCancelled
from snappy.core.scripts.catalogue.backup import ScriptBackupResult
from snappy.core.scripts.execution.contracts import CommandCancelled, CommandResult
from snappy.core.scripts.execution.preparation import PreparedExecution


class ActionTask(Task):
    """One uniquely identified action and its injected execution handler."""

    def __init__(self, action: d.Action, handler: Callable, *, stop_on_error: bool):
        # PylizLib correlates task signals by name, so use the stable node ID.
        super().__init__(action.id, abort_all_on_error=stop_on_error)
        self.action = action
        self.handler = handler

    def execute(self):
        try:
            return self.handler(self.action, self)
        except (QtCancelled, CommandCancelled, FileActionCancelled, CatalogueActionCancelled):
            if not self.is_cancelled:
                raise
            return None


def build_operation(prepared: PreparedExecution, handler: Callable) -> Operation:
    """Create one operation and one task per action, in the saved order."""
    actions = [node for node in prepared.execution.script.nodes if isinstance(node, d.Action)]
    if not actions:
        raise ValueError("An execution needs at least one action")
    tasks: list[Task] = []
    tasks.extend(
        ActionTask(action, handler, stop_on_error=prepared.execution.script.stop_on_error)
        for action in actions
    )
    return Operation(tasks, OperationInfo(prepared.execution.id, prepared.execution.script.name))


def summarize_operation(prepared: PreparedExecution, operation: Operation) -> d.Execution:
    """Translate finished task states into the product's local execution record.

    Call only after the operation has stopped. Pending tasks after an error are
    skipped; PylizLib's failed operation can represent completed-with-errors.
    """
    if operation.running or operation.status in (
        OperationStatus.Pending,
        OperationStatus.InProgress,
    ):
        raise ValueError("Operation is not finished")
    actions = [node for node in prepared.execution.script.nodes if isinstance(node, d.Action)]
    if operation.info.name != prepared.execution.id or len(operation.tasks) != len(actions):
        raise ValueError("Operation does not belong to this execution")
    if any(
        not isinstance(task, ActionTask) or task.action != action
        for task, action in zip(operation.tasks, actions, strict=True)
    ):
        raise ValueError("Operation actions do not match this execution")
    results = []
    for task in operation.tasks:
        if not isinstance(task, ActionTask):
            raise ValueError("Unexpected task type")
        status = {
            OperationStatus.Pending: d.ActionStatus.SKIPPED,
            OperationStatus.InProgress: d.ActionStatus.RUNNING,
            OperationStatus.Completed: d.ActionStatus.COMPLETED,
            OperationStatus.Failed: d.ActionStatus.FAILED,
            OperationStatus.Cancelled: d.ActionStatus.CANCELLED,
        }[task.status]
        # A shell that returned a successful result completed its action even
        # if Stop arrived just before PylizLib updated the task status.
        if status is d.ActionStatus.CANCELLED and isinstance(
            task.result,
            (
                QtResult,
                CommandResult,
                FileActionResult,
                ScriptBackupResult,
                ZipExtractionResult,
                LocalBackupResult,
                LocalReplacementResult,
            ),
        ):
            status = d.ActionStatus.COMPLETED
        results.append(d.ActionResult(task.action.id, task.action.name, status))
    if operation.is_cancelled():
        # PylizLib can report Failed when an earlier task failed before Stop.
        # The user's final request still determines the overall run outcome.
        outcome = d.ExecutionStatus.CANCELLED
    elif operation.status is OperationStatus.Failed:
        outcome = (
            d.ExecutionStatus.FAILED
            if prepared.execution.script.stop_on_error
            else d.ExecutionStatus.COMPLETED_WITH_ERRORS
        )
    else:
        outcome = d.ExecutionStatus.SUCCEEDED
    return replace(prepared.execution, status=outcome, results=tuple(results))

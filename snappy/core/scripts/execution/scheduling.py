"""Plan worker segments around interactions and account for unrun actions."""

from dataclasses import replace
from itertools import groupby

from snappy.core.scripts import domain as d
from snappy.core.scripts.execution.preparation import PreparedExecution

INTERACTIONS = (d.InputNode, d.ShowAlert, d.InstallSnapshot)


def validate_actions(prepared: PreparedExecution) -> None:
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


def execution_segments(actions):
    """Keep contiguous worker actions together and isolate each interaction."""
    for _, group in groupby(
        actions, key=lambda node: node.id if isinstance(node, INTERACTIONS) else None
    ):
        yield tuple(group)


def complete_execution(
    execution: d.Execution,
    results_by_id: dict[str, d.ActionResult],
    *,
    cancelled: bool,
    errors: bool,
) -> d.Execution:
    script = execution.script
    halted = errors and script.stop_on_error
    if cancelled:
        status = d.ExecutionStatus.CANCELLED
    elif halted:
        status = d.ExecutionStatus.FAILED
    elif errors:
        status = d.ExecutionStatus.COMPLETED_WITH_ERRORS
    else:
        status = d.ExecutionStatus.SUCCEEDED
    results = tuple(
        results_by_id.get(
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
    return replace(execution, status=status, results=results)

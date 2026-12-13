from dataclasses import replace
from datetime import UTC, datetime

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_operation import build_operation, summarize_operation
from snappy.model.script_management.execution_snapshot import PreparedExecution

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (
        d.ManualTrigger("play", "Play"),
        d.RunCommand("a", "Same", command_id="cmd"),
        d.RunCommand("b", "Same", command_id="cmd"),
    ),
)


def prepared(stop_on_error):
    script = replace(SCRIPT, stop_on_error=stop_on_error)
    return PreparedExecution(d.Execution("run", script, "play", NOW), (), ())


@pytest.mark.parametrize(
    "stop,expected,states",
    [
        (True, d.ExecutionStatus.FAILED, (d.ActionStatus.FAILED, d.ActionStatus.SKIPPED)),
        (
            False,
            d.ExecutionStatus.COMPLETED_WITH_ERRORS,
            (d.ActionStatus.FAILED, d.ActionStatus.COMPLETED),
        ),
    ],
)
def test_error_policy_and_node_identity(stop, expected, states):
    run = prepared(stop)
    seen = []

    def handler(action, task):
        seen.append(action.id)
        if action.id == "a":
            raise ValueError("controlled failure")

    operation = build_operation(run, handler)
    operation.execute()
    result = summarize_operation(run, operation)
    assert result.status == expected
    assert tuple(item.status for item in result.results) == states
    assert [item.node_id for item in result.results] == ["a", "b"]
    assert seen == (["a"] if stop else ["a", "b"])


def test_stop_before_start_cancels_only_its_operation():
    run = prepared(True)
    seen = []
    first = build_operation(run, lambda action, task: seen.append(action.id))
    second = build_operation(run, lambda action, task: seen.append(action.id))
    first.stop()
    first.execute()
    second.execute()
    assert summarize_operation(run, first).status == d.ExecutionStatus.CANCELLED
    assert summarize_operation(run, second).status == d.ExecutionStatus.SUCCEEDED
    assert seen == ["a", "b"]


def test_rejects_result_from_another_execution():
    run = prepared(True)
    other = replace(run, execution=replace(run.execution, id="other"))
    operation = build_operation(run, lambda action, task: None)
    operation.execute()
    with pytest.raises(ValueError, match="does not belong"):
        summarize_operation(other, operation)


def test_stop_after_prior_failure_is_cancelled():
    run = prepared(False)
    operation = None

    def handler(action, task):
        if action.id == "a":
            raise ValueError("controlled failure")
        operation.stop()

    operation = build_operation(run, handler)
    operation.execute()
    result = summarize_operation(run, operation)
    assert result.status == d.ExecutionStatus.CANCELLED
    assert result.results[0].status == d.ActionStatus.FAILED


def test_stop_after_confirmed_shell_completion_preserves_node_result():
    from pylizlib.qt.processes import CommandResult

    run = prepared(True)
    operation = None

    def handler(action, task):
        operation.stop()
        return CommandResult(0)

    operation = build_operation(run, handler)
    operation.execute()
    result = summarize_operation(run, operation)
    assert result.status == d.ExecutionStatus.CANCELLED
    assert result.results[0].status == d.ActionStatus.COMPLETED
    assert result.results[1].status == d.ActionStatus.CANCELLED

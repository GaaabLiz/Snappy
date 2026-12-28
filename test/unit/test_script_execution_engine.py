"""Headless tests for core execution orchestration."""

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

from snappy.core.scripts import domain as d
from snappy.core.scripts.execution.contracts import CommandResult, ExecutionObserver
from snappy.core.scripts.execution.engine import ExecutionEngine
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.core.scripts.history.store import ExecutionHistory

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class QueueScheduler:
    def __init__(self):
        self.pending = []
        self.started = []
        self.engine = None

    def submit(self, run_id, phase, callback):
        self.pending.append((run_id, phase, callback))

    def run_next(self):
        run_id, phase, callback = self.pending.pop(0)
        try:
            result = callback()
        except Exception as error:
            self.engine.worker_finished(run_id, phase, None, error)
        else:
            self.engine.worker_finished(run_id, phase, result, None)

    def start(self, prepared, handler):
        self.started.append(prepared)
        task = SimpleNamespace(is_cancelled=False)
        results = []
        failed = False
        for action in prepared.execution.script.nodes:
            if not isinstance(action, d.Action):
                continue
            try:
                handler(action, task)
            except Exception as error:
                failed = True
                results.append(
                    d.ActionResult(action.id, action.name, d.ActionStatus.FAILED, detail=str(error))
                )
            else:
                results.append(d.ActionResult(action.id, action.name, d.ActionStatus.COMPLETED))
        execution = replace(
            prepared.execution,
            status=(d.ExecutionStatus.FAILED if failed else d.ExecutionStatus.SUCCEEDED),
            results=tuple(results),
        )
        self.engine.segment_finished(execution.id, execution)
        return execution.id

    def stop(self, run_id):
        return False


def make_engine(tmp_path, *, executor, observer=None):
    scheduler = QueueScheduler()
    execution_root = tmp_path / "runs"
    execution_root.mkdir()
    engine = ExecutionEngine(
        ExecutionHistory(tmp_path / "history.sqlite"),
        execution_root,
        scheduler=scheduler,
        observer=observer or ExecutionObserver(),
        executor=executor,
    )
    scheduler.engine = engine
    return engine, scheduler


def make_prepared(*nodes, commands=()):
    script = d.Script("job", "Job", "Ada", NOW, NOW, (d.ManualTrigger("play", "Play"), *nodes))
    results = tuple(
        d.ActionResult(node.id, node.name, d.ActionStatus.WAITING)
        for node in nodes
        if isinstance(node, (d.Action, d.InputNode))
    )
    execution = d.Execution(uuid4().hex, script, "play", NOW, results=results)
    return PreparedExecution(execution, tuple(commands), ())


def test_engine_uses_injected_executor_and_publishes_success(tmp_path):
    requests = []
    outputs = []

    class Executor:
        def run(self, request, **kwargs):
            requests.append((request, kwargs))
            kwargs["output"]("hello")
            kwargs["stream_output"]("stdout", b"hello")
            return CommandResult(0)

    command = d.Command("cmd", "Echo", "Ada", NOW, NOW, "printf hello", "sh", "/bin/sh")
    action = d.RunCommand("run", "Echo", command_id="cmd")
    finished = []
    engine, scheduler = make_engine(
        tmp_path,
        executor=Executor(),
        observer=ExecutionObserver(
            output=lambda run_id, node_id, text: outputs.append((run_id, node_id, text)),
            finished=lambda run_id, execution: finished.append((run_id, execution)),
        ),
    )
    prepared = make_prepared(action, commands=(command,))

    run_id = engine.start(prepared)
    scheduler.run_next()  # prepare
    scheduler.run_next()  # finish

    request, kwargs = requests[0]
    assert request.text == "printf hello"
    assert request.directory.exists()
    assert callable(kwargs["is_cancelled"])
    assert outputs == [(run_id, "run", "hello")]
    assert finished[0][0] == run_id
    assert finished[0][1].status is d.ExecutionStatus.SUCCEEDED
    assert finished[0][1].results[0].output == "hello"


def test_stop_during_prepare_finishes_cancelled_without_starting_segment(tmp_path):
    finished = []
    engine, scheduler = make_engine(
        tmp_path,
        executor=SimpleNamespace(run=lambda *args, **kwargs: CommandResult(0)),
        observer=ExecutionObserver(finished=lambda run_id, execution: finished.append(execution)),
    )
    prepared = make_prepared(d.ShowAlert("alert", "Alert", message="Done"))

    run_id = engine.start(prepared)
    assert engine.stop(run_id)
    scheduler.run_next()  # prepare sees the pending stop when it advances
    scheduler.run_next()  # finish

    assert scheduler.started == []
    assert finished[0].status is d.ExecutionStatus.CANCELLED
    assert engine.active_ids() == ()


def test_alert_is_resolved_and_acknowledged_without_qt(tmp_path):
    alerts = []
    finished = []
    engine, scheduler = make_engine(
        tmp_path,
        executor=SimpleNamespace(run=lambda *args, **kwargs: CommandResult(0)),
        observer=ExecutionObserver(
            alert_requested=lambda run_id, node, message: alerts.append((run_id, node.id, message)),
            finished=lambda run_id, execution: finished.append(execution),
        ),
    )
    prepared = make_prepared(d.ShowAlert("alert", "Alert", message="Done"))

    run_id = engine.start(prepared)
    scheduler.run_next()  # prepare
    scheduler.run_next()  # resolve alert text
    assert alerts == [(run_id, "alert", "Done")]
    engine.acknowledge_alert(run_id, "alert")
    scheduler.run_next()  # finish

    assert finished[0].status is d.ExecutionStatus.SUCCEEDED
    assert finished[0].results[0].status is d.ActionStatus.COMPLETED

from dataclasses import replace
from datetime import UTC, datetime
from threading import Event

from snappy.core.scripts import domain as d
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.model.scripts.pool import ExecutionPool

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Same", command_id="cmd")),
)


def test_concurrent_runs_stop_only_selected(qtbot):
    pool = ExecutionPool(max_threads=2)
    first_started, second_started, release = Event(), Event(), Event()
    results = {}
    pool.finished.connect(lambda run_id, result: results.update({run_id: result}))
    first = PreparedExecution(d.Execution("one", SCRIPT, "play", NOW), (), ())
    second = replace(first, execution=replace(first.execution, id="two"))

    def action(started):
        def execute(node, task):
            started.set()
            while not release.wait(0.01):
                if task.is_cancelled:
                    return

        return execute

    pool.start(first, action(first_started))
    pool.start(second, action(second_started))
    try:
        qtbot.waitUntil(lambda: first_started.is_set() and second_started.is_set(), timeout=5000)
        assert pool.stop("one")
        qtbot.waitUntil(lambda: "one" in results, timeout=5000)
        assert results["one"].status == d.ExecutionStatus.CANCELLED
        assert "two" in pool.active_ids()
    finally:
        release.set()
    qtbot.waitUntil(lambda: "two" in results, timeout=5000)
    assert results["two"].status == d.ExecutionStatus.SUCCEEDED
    assert not pool.active_ids()


def test_queued_stop_does_not_start_action(qtbot):
    pool = ExecutionPool(max_threads=1)
    started, release = Event(), Event()
    seen, results = [], {}
    pool.finished.connect(lambda run_id, result: results.update({run_id: result}))
    first = PreparedExecution(d.Execution("one", SCRIPT, "play", NOW), (), ())
    second = replace(first, execution=replace(first.execution, id="two"))

    def blocking(action, task):
        started.set()
        release.wait(5)

    pool.start(first, blocking)
    pool.start(second, lambda action, task: seen.append(action.id))
    try:
        qtbot.waitUntil(started.is_set, timeout=5000)
        assert pool.stop("two")
    finally:
        release.set()
    qtbot.waitUntil(lambda: len(results) == 2, timeout=5000)
    assert results["two"].status == d.ExecutionStatus.CANCELLED
    assert not seen


def test_failed_runner_start_does_not_leave_active_run(qtbot, monkeypatch):
    import pytest
    from pylizlib.qt.handler.operation_runner import OperationRunner

    def fail(_runner):
        raise RuntimeError("could not start")

    monkeypatch.setattr(OperationRunner, "start", fail)
    pool = ExecutionPool()
    prepared = PreparedExecution(d.Execution("one", SCRIPT, "play", NOW), (), ())
    with pytest.raises(RuntimeError, match="could not start"):
        pool.start(prepared, lambda action, task: None)
    assert pool.active_ids() == ()


def test_stop_interrupts_simulated_lock_wait(qtbot):
    from threading import Lock

    lock, entered = Lock(), Event()
    lock.acquire()
    pool = ExecutionPool()
    results = []
    pool.finished.connect(lambda run_id, result: results.append(result))
    prepared = PreparedExecution(d.Execution("one", SCRIPT, "play", NOW), (), ())

    def waiting_action(action, task):
        entered.set()
        while not task.is_cancelled:
            if lock.acquire(timeout=0.01):
                lock.release()
                return

    pool.start(prepared, waiting_action)
    try:
        qtbot.waitUntil(entered.is_set, timeout=5000)
        assert pool.stop("one")
        qtbot.waitUntil(lambda: bool(results), timeout=5000)
        assert results[0].status == d.ExecutionStatus.CANCELLED
        assert lock.locked()
    finally:
        lock.release()
        pool.pool.waitForDone(5000)


def test_completed_runs_release_handlers_and_runners(qtbot):
    import gc
    import weakref

    from pylizlib.qt.handler.operation_runner import OperationRunner

    pool = ExecutionPool()
    references = []
    for index in range(10):
        prepared = PreparedExecution(d.Execution(str(index), SCRIPT, "play", NOW), (), ())

        def handler(action, task):
            return None

        references.extend((weakref.ref(prepared), weakref.ref(handler)))
        pool.start(prepared, handler)
    del prepared, handler
    qtbot.waitUntil(lambda: not pool.active_ids(), timeout=5000)
    qtbot.waitUntil(lambda: not pool.findChildren(OperationRunner), timeout=5000)
    assert pool.pool.waitForDone(5000)
    gc.collect()
    assert all(ref() is None for ref in references)

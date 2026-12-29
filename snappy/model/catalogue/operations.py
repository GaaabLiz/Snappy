"""Schedule catalogue workers and track which task can cancel an access wait."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from pylizlib.qt.handler.operation_core import Operation
from pylizlib.qt.handler.operation_domain import OperationInfo
from pylizlib.qt.handler.operation_runner import OperationRunner, RunnerStatistics

from snappy.model.catalogue.tasks import CatalogueTask

if TYPE_CHECKING:
    from snappy.core.snap import SnapshotOperationUpdate


class CatalogueOperationCoordinator:
    """Own the active task and retain one-shot runners until they finish.

    The dashboard calls this coordinator on the GUI thread and shares its busy
    flag with search and settings. The dashboard decides when to publish feedback
    and refresh its cached data.
    """

    def __init__(self, on_update: Callable[[SnapshotOperationUpdate], None]) -> None:
        self.active = False
        self._active_task: CatalogueTask | None = None
        self._action_runners: list[OperationRunner] = []
        self._on_update = on_update

    def start_refresh(
        self, runner: OperationRunner, task: CatalogueTask, info: OperationInfo
    ) -> None:
        """Prepare the catalogue task and schedule it on the reusable refresh runner."""
        self.active = True
        try:
            task.prepare()
            self._active_task = task
            runner.clear()
            runner.add(Operation([task], info))
            runner.start()
        except Exception:
            self.release()
            raise

    def start_action(
        self,
        name: str,
        description: str,
        action: Callable[[], object],
        *,
        on_started: Callable[[str], None],
        on_finished: Callable[[RunnerStatistics, CatalogueTask], None],
        on_launch_error: Callable[[Exception], None],
        is_cancelled: Callable[[], bool] | None = None,
    ) -> bool:
        """Schedule a catalogue action on a dedicated runner.

        When the runner finishes, detach the worker before handing its result
        to the dashboard. The dashboard releases the busy flag after feedback.
        A launch error is reported while the flag is still set.
        """
        task = (
            CatalogueTask(name, action, self._on_update)
            if is_cancelled is None
            else CatalogueTask(name, action, self._on_update, is_cancelled=is_cancelled)
        )
        info = OperationInfo(name=name, description=description)
        operation = Operation([task], info)
        runner = OperationRunner(abort_all_on_error=True)
        self._action_runners.append(runner)

        def finish(stats: RunnerStatistics) -> None:
            self._discard_action_runner(runner)
            self._active_task = None
            on_finished(stats, task)

        runner.runner_finish.connect(finish)
        self._active_task = task
        self.active = True
        on_started(description)
        try:
            runner.add(operation)
            runner.start()
        except Exception as error:
            self._discard_action_runner(runner)
            on_launch_error(error)
            self.release()
            return False
        return True

    def _discard_action_runner(self, runner: OperationRunner) -> None:
        if runner in self._action_runners:
            self._action_runners.remove(runner)

    def cancel_wait(self) -> None:
        """Ask the active task to cancel its wait at the next safe point."""
        if self._active_task is not None:
            self._active_task.request_cancellation()

    def release(self) -> None:
        """Clear the worker and allow the dashboard to start another operation."""
        self._active_task = None
        self.active = False

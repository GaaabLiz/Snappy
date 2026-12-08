"""Script command runner with a configurable graceful-cancellation interval."""

from collections.abc import Callable

from PySide6.QtCore import QCoreApplication
from pylizlib.qt.processes import (
    CommandCancelled,
    CommandResult,
    ShellCommand,
    ShellRunner,
    StopRequested,
    StreamSink,
    _CommandExecution,
)


# pylizlib currently fixes its POSIX cancellation delay at 0.5 seconds. Subclass its execution
# object to change only that interval while retaining its process and stream handling.
class _ScriptCommandExecution(_CommandExecution):
    """Use Snappy's configured grace period after sending SIGTERM."""

    def __init__(
        self,
        command: ShellCommand,
        output: Callable[[str], None] | None,
        stream_output: StreamSink | None,
        is_cancelled: StopRequested | None,
        get_cancellation_grace_period_seconds: Callable[[], float],
    ):
        super().__init__(command, output, stream_output, is_cancelled)
        self.get_cancellation_grace_period_seconds = get_cancellation_grace_period_seconds

    def _cancel(self, now: float):
        """Send SIGTERM as usual, then use Snappy's interval before forcing the process down."""
        super()._cancel(now)
        if self.force_stop_at is not None:
            grace_period = max(0.0, self.get_cancellation_grace_period_seconds())
            self.force_stop_at = now + grace_period
            if grace_period == 0:
                self._force_stop()


class ScriptShellRunner(ShellRunner):
    """ShellRunner that lets Snappy configure command cancellation grace time."""

    def __init__(self, cancellation_grace_period_seconds: float):
        self.cancellation_grace_period_seconds = max(0.0, cancellation_grace_period_seconds)

    def run(
        self,
        command: ShellCommand,
        output: Callable[[str], None] | None = None,
        *,
        stream_output: StreamSink | None = None,
        is_cancelled: StopRequested | None = None,
    ) -> CommandResult:
        """Run one shell command using the configured SIGTERM grace interval."""
        if QCoreApplication.instance() is None:
            raise RuntimeError("The Qt application must be initialized before running a command.")
        if is_cancelled is not None and is_cancelled():
            raise CommandCancelled("Script cancelled.")
        return _ScriptCommandExecution(
            command,
            output,
            stream_output,
            is_cancelled,
            lambda: self.cancellation_grace_period_seconds,
        ).execute()

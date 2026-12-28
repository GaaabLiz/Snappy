"""Framework-independent boundaries for asynchronous script execution."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pylizlib.core.os.shells import ShellFamily

from snappy.core.scripts.execution.preparation import PreparedExecution


@dataclass(frozen=True)
class CommandRequest:
    executable: str
    family: ShellFamily
    text: str
    directory: Path
    timeout_seconds: float
    output_encoding: str
    environment: Mapping[str, str]
    load_profile: bool
    interactive: bool


@dataclass(frozen=True)
class CommandResult:
    exit_code: int


class CommandError(RuntimeError):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


class CommandCancelled(CommandError):
    """The caller stopped the command."""


class CommandExecutor(Protocol):
    def run(
        self,
        request: CommandRequest,
        *,
        output: Callable | None,
        stream_output: Callable | None,
        is_cancelled: Callable[[], bool],
        on_terminal: Callable | None,
    ) -> CommandResult: ...


class ExecutionScheduler(Protocol):
    """Return completions to the engine on its owning thread."""

    def submit(self, run_id: str, phase: str, callback: Callable) -> None: ...
    def start(self, prepared: PreparedExecution, handler: Callable) -> str: ...
    def stop(self, run_id: str) -> bool: ...


def _ignore(*args: object) -> None:
    pass


@dataclass(frozen=True)
class ExecutionObserver:
    """Optional callbacks. Output and terminal events can arrive on worker threads."""

    output: Callable = _ignore
    terminal_requested: Callable = _ignore
    catalogue_update: Callable = _ignore
    input_requested: Callable = _ignore
    alert_requested: Callable = _ignore
    interaction_closed: Callable = _ignore
    phase_changed: Callable = _ignore
    stopping: Callable = _ignore
    finished: Callable = _ignore
    start_failed: Callable = _ignore
    history_error: Callable = _ignore

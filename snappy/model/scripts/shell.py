"""Translate shell requests and process outcomes at the Qt boundary."""

from pylizlib.qt import processes

from snappy.core.scripts.actions.shell import ShellActionHandler as CoreShellHandler
from snappy.core.scripts.execution.contracts import (
    CommandCancelled,
    CommandError,
    CommandRequest,
    CommandResult,
)


class QtCommandExecutor:
    def __init__(self, runner: processes.ShellRunner | None = None):
        self.runner = runner or processes.ShellRunner()

    def run(
        self, request: CommandRequest, *, output, stream_output, is_cancelled, on_terminal
    ) -> CommandResult:
        command = processes.ShellCommand(
            request.executable,
            request.family,
            request.text,
            request.directory,
            request.timeout_seconds,
            request.output_encoding,
            request.environment,
            load_profile=request.load_profile,
            interactive=request.interactive,
        )
        try:
            result = self.runner.run(
                command,
                output=output,
                stream_output=stream_output,
                is_cancelled=is_cancelled,
                on_terminal=on_terminal,
            )
        except processes.CommandCancelled as error:
            raise CommandCancelled(str(error), error.code) from error
        except processes.CommandError as error:
            raise CommandError(str(error), error.code) from error
        return CommandResult(result.exit_code)


class ShellActionHandler(CoreShellHandler):
    """Default Qt binding for standalone operations."""

    def __init__(self, prepared, directory, *, runner=None, **options):
        super().__init__(prepared, directory, runner=QtCommandExecutor(runner), **options)

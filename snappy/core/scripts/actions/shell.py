"""Run a captured command action via an injected executor."""

import os
from collections.abc import Callable
from pathlib import Path

from pylizlib.core.data.text.stream import StreamTextDecoder
from pylizlib.core.os.shells import ShellFamily

from snappy.core.scripts import domain as d
from snappy.core.scripts.execution.contracts import CommandExecutor, CommandRequest
from snappy.core.scripts.execution.output import command_output_encoding
from snappy.core.scripts.execution.preparation import PreparedExecution


class ShellActionHandler:
    """Execute CLI nodes with the run's captured definitions and directory.

    ``output`` receives the node ID and text; ``on_terminal`` is required
    for interactive commands. The handler itself does not open widgets.
    """

    def __init__(
        self,
        prepared: PreparedExecution,
        directory: Path,
        *,
        output: Callable | None = None,
        on_terminal: Callable | None = None,
        stream_output: Callable | None = None,
        runner: CommandExecutor,
    ):
        self.commands = {command.id: command for command in prepared.commands}
        self.variables = {variable.key: variable.value for variable in prepared.variables}
        self.directory = Path(directory)
        self.output = output
        self.on_terminal = on_terminal
        self.stream_output = stream_output
        self.runner = runner

    def __call__(self, action: d.Action, task, *, stdout: Callable[[str], None] | None = None):
        if not isinstance(action, d.RunCommand):
            raise ValueError("Only command actions are supported by this handler")
        command = self.commands.get(action.command_id)
        if command is None:
            raise ValueError("Captured command is unavailable")
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith("SNAPPY_VAR_")
        }
        for key in command.variables:
            value = self.variables.get(key)
            if value is None:
                raise ValueError("Captured variable is unavailable")
            environment[f"SNAPPY_VAR_{key}"] = str(value)
        request = CommandRequest(
            command.executable,
            ShellFamily(command.shell),
            command.text,
            self.directory,
            command.timeout_seconds,
            command.output_encoding,
            environment,
            load_profile=command.load_profile,
            interactive=command.interactive,
        )
        output = None
        if self.output is not None:
            output_callback = self.output

            def output(text):
                output_callback(action.id, text)

        decoder = None
        if stdout is not None:
            decoder = StreamTextDecoder(command_output_encoding(command))

        def stream_output(stream, data):
            if self.stream_output is not None:
                self.stream_output(action.id, stream, data)
            if (
                stream == "stdout"
                and stdout is not None
                and decoder is not None
                and (text := decoder.decode(data))
            ):
                stdout(text)

        try:
            return self.runner.run(
                request,
                output=output,
                stream_output=stream_output if self.stream_output or decoder is not None else None,
                is_cancelled=lambda: task.is_cancelled,
                on_terminal=self.on_terminal,
            )
        finally:
            if (
                stdout is not None
                and decoder is not None
                and (tail := decoder.decode(b"", final=True))
            ):
                stdout(tail)

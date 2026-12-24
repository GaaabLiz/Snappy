"""Run a captured command action using PylizLib's shell service."""

import os
from collections.abc import Callable
from pathlib import Path

from pylizlib.core.data.text.stream import StreamTextDecoder
from pylizlib.core.os.shells import ShellFamily
from pylizlib.qt.processes import ShellCommand, ShellRunner

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_snapshot import PreparedExecution


class ShellActionHandler:
    """Execute CLI nodes with the run's captured definitions and directory.

    ``output`` receives the node ID and text; ``on_terminal`` is required by
    PylizLib for interactive commands. The handler itself does not open widgets.
    """

    def __init__(
        self,
        prepared: PreparedExecution,
        directory: Path,
        *,
        output: Callable | None = None,
        on_terminal: Callable | None = None,
        stream_output: Callable | None = None,
        runner: ShellRunner | None = None,
    ):
        self.commands = {command.id: command for command in prepared.commands}
        self.variables = {variable.key: variable.value for variable in prepared.variables}
        self.directory = Path(directory)
        self.output = output
        self.on_terminal = on_terminal
        self.stream_output = stream_output
        self.runner = runner or ShellRunner()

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
        request = ShellCommand(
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
            encoding = (
                "utf-8" if os.name == "nt" and command.interactive else command.output_encoding
            )
            decoder = StreamTextDecoder(encoding)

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

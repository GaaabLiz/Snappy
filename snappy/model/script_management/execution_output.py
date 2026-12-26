"""Read linked command output from its private run log on demand."""

import os
from dataclasses import dataclass
from io import StringIO
from pathlib import Path

from pylizlib.core.data.text.stream import StreamTextDecoder
from pylizlib.core.log.run_logs import read_log_chunk


def _noop():
    return None


def command_output_encoding(command) -> str:
    """Return the decoder used for one command's displayed and linked output."""
    return "utf-8" if os.name == "nt" and command.interactive else command.output_encoding


@dataclass(frozen=True)
class FileBackedText:
    """A text output stored in a run log and decoded only when a consumer needs it."""

    path: Path
    encoding: str

    def read(self, check_stop=None) -> str:
        """Decode the log in bounded byte chunks into the consumer's string value."""
        if check_stop is None:
            check_stop = _noop
        decoder = StreamTextDecoder(self.encoding)
        output = StringIO()
        offset = 0
        while True:
            check_stop()
            chunk = read_log_chunk(self.path, offset, 1024 * 1024)
            if not chunk:
                break
            output.write(decoder.decode(chunk))
            offset += len(chunk)
        check_stop()
        tail = decoder.decode(b"", final=True)
        if tail:
            output.write(tail)
        return output.getvalue()

    def __str__(self) -> str:
        return self.read()

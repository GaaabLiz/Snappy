"""Values shared by the shell-command editor and its definition adapter."""

from dataclasses import dataclass

from pylizlib.core.os.shells import Shell as Shell
from pylizlib.core.os.shells import ShellProfile as ShellProfile


@dataclass(frozen=True)
class Variable:
    key: str
    value: str


@dataclass(frozen=True)
class Command:
    id: str
    name: str
    shell: Shell
    executable: str
    text: str
    variables: tuple[str, ...] = ()
    timeout_seconds: int = 60
    output_encoding: str = ""
    load_profile: bool = False
    interactive: bool = False



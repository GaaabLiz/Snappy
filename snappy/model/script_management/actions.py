"""Execute the built-in actions and run explicitly started shell commands."""

import os
import shutil
import stat
from codecs import BOM_UTF8, getincrementaldecoder
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.paths.identity import same_filesystem_entry
from pylizlib.core.os.paths.safety import assert_no_link_components
from pylizlib.core.os.snap import BackupType, SnapshotCatalogue
from PySide6.QtCore import QProcess, QProcessEnvironment

from snappy.application.i18n import tr
from snappy.model.catalogue_commands import create_manual_backup
from snappy.model.script_management.domain import (
    Command,
    CreateBackup,
    ReplaceText,
    ScriptEvent,
    Shell,
)
from snappy.model.script_management.storage import relative_file_path


class CommandError(RuntimeError):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


def replace_text(
    action: ReplaceText, event: ScriptEvent | None, *, protected: tuple[Path, ...] = ()
) -> None:
    if event is None:
        path = Path(action.path)
    else:
        root = dict(event.associations).get(action.folder_id)
        if root is None:
            raise ValueError(tr("The selected association is missing from this installation."))
        path = root.joinpath(*relative_file_path(action.path).parts)

    assert_no_link_components(path)
    resolved = path.resolve(strict=True)
    if any(
        same_filesystem_entry(ancestor, root)
        for root in protected
        for ancestor in (resolved, *resolved.parents)
    ):
        raise ValueError(tr("Choose a file outside the catalogue and backup directories."))
    parent = path.parent.stat()
    initial = path.lstat()
    if not stat.S_ISREG(initial.st_mode):
        raise ValueError(tr("The script target must be an existing regular file."))

    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(AtomicFile.open_file(path, flags), "rb") as source:
        if not os.path.samestat(initial, os.fstat(source.fileno())):
            raise ValueError(tr("The target file changed while the script was running."))
        original = source.read()
    bom = BOM_UTF8 if original.startswith(BOM_UTF8) else b""
    text = original[len(bom) :].decode("utf-8")
    if "\x00" in text:
        raise ValueError(tr("The script requires a UTF-8 text file."))
    # Multiline editor input uses LF. Adapt it to a file with uniform CRLF endings.
    newline = "\r\n" if "\r\n" in text and "\n" not in text.replace("\r\n", "") else "\n"
    search = action.find.replace("\r\n", "\n").replace("\n", newline)
    replacement = action.replacement.replace("\r\n", "\n").replace("\n", newline)
    index = text.find(search)
    if index < 0 or text.find(search, index + 1) != -1:
        raise ValueError(tr("The text to replace must appear exactly once."))
    updated = (text[:index] + replacement + text[index + len(search) :]).encode("utf-8")

    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(bom + updated)
            file.flush()
            os.fsync(file.fileno())
        assert_no_link_components(path)
        current = path.lstat()
        if (
            not os.path.samestat(parent, path.parent.stat())
            or not os.path.samestat(initial, current)
            or (initial.st_size, initial.st_mtime_ns, initial.st_ctime_ns)
            != (current.st_size, current.st_mtime_ns, current.st_ctime_ns)
        ):
            raise ValueError(tr("The target file changed while the script was running."))
        shutil.copystat(path, temporary, follow_symlinks=False)
        os.utime(temporary, None)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def create_backup(
    catalogue: SnapshotCatalogue, action: CreateBackup, event: ScriptEvent | None
) -> None:
    snapshot_id = action.snapshot_id or (event.snapshot_id if event else None)
    if not snapshot_id:
        raise ValueError(tr("The event did not provide a snapshot to back up."))
    snapshot = catalogue.get_by_id(snapshot_id)
    if snapshot is None or catalogue.settings.backup_path is None:
        raise ValueError(tr("The snapshot or backup folder is unavailable."))
    backup_type = (
        BackupType.ASSOCIATED_DIRECTORIES if action.local else BackupType.SNAPSHOT_DIRECTORY
    )
    create_manual_backup(
        catalogue, snapshot, backup_type, expected_backup_path=catalogue.settings.backup_path
    )


class ShellRunner:
    """Run a configured interpreter without invoking an intermediate shell."""

    def run(self, command: Command, variables: dict[str, str], directory: Path, output) -> None:
        process = QProcess()
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        process.setWorkingDirectory(str(directory))
        environment = QProcessEnvironment.systemEnvironment()
        for key in command.variables:
            environment.insert(f"SNAPPY_VAR_{key}", variables[key])
        process.setProcessEnvironment(environment)
        arguments = (
            ["-c", command.text]
            if command.shell is Shell.POSIX
            else ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command.text]
        )
        process.start(command.executable, arguments)
        if not process.waitForStarted(min(5000, command.timeout_seconds * 1000)):
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(2000)
            raise CommandError(tr("Could not start the configured shell."))

        # Wait in short intervals to forward output and enforce the per-command timeout.
        process.closeWriteChannel()
        decoder = getincrementaldecoder("utf-8")(errors="replace")
        deadline = monotonic() + command.timeout_seconds
        try:
            while process.state() != QProcess.ProcessState.NotRunning:
                if monotonic() >= deadline:
                    raise CommandError(tr("The command exceeded its timeout."))
                process.waitForReadyRead(100)
                chunk = decoder.decode(process.readAll().data())
                if chunk:
                    output(chunk)
            tail = decoder.decode(process.readAll().data(), final=True)
            if tail:
                output(tail)
            code = process.exitCode()
            if process.exitStatus() != QProcess.ExitStatus.NormalExit or code != 0:
                raise CommandError(tr("The shell command failed."), code)
        finally:
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(2000)

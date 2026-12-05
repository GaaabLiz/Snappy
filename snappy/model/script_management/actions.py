"""Execute the built-in actions and run explicitly started shell commands."""

import codecs
import os
import platform
import re
import shutil
import signal
import stat
import subprocess
from contextlib import ExitStack, suppress
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp
from time import monotonic

from pylizlib.core.data.text.encoding import EncodingDetector
from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.durability import rename_and_sync
from pylizlib.core.os.paths.identity import same_filesystem_entry
from pylizlib.core.os.paths.safety import assert_no_link_components
from pylizlib.core.os.snap import BackupType, SnapshotCatalogue
from PySide6.QtCore import QProcess, QProcessEnvironment

from snappy.application.i18n import tr
from snappy.model.catalogue_commands import create_manual_backup
from snappy.model.script_management.domain import (
    Command,
    CreateBackup,
    ReplaceLocation,
    ReplaceText,
    ScriptEvent,
    Shell,
    Trigger,
)
from snappy.model.script_management.replacement import updated_text
from snappy.model.script_management.storage import relative_file_path


class CommandError(RuntimeError):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class _PreparedReplacement:
    path: Path
    temporary: Path
    original: os.stat_result
    parent: os.stat_result
    digest: bytes


def replace_text(
    action: ReplaceText,
    event: ScriptEvent | None,
    *,
    catalogue: SnapshotCatalogue | None = None,
    protected: tuple[Path, ...] = (),
    confirmed_paths: tuple[Path, ...] | None = None,
) -> tuple[Path, ...]:
    paths = replacement_paths(action, event, catalogue)
    if confirmed_paths is not None and set(paths) != set(confirmed_paths):
        raise ValueError(tr("The target files changed. Review the confirmation and try again."))
    with ExitStack() as cleanup:
        prepared = []
        changed = []
        for path in paths:
            try:
                replacement = _prepare_file(path, action, protected, cleanup)
            except (OSError, ValueError) as error:
                if len(paths) == 1:
                    raise
                raise ValueError(f"{path}\n{error}") from error
            if replacement is not None:
                prepared.append(replacement)

        identities: dict[tuple[int, int], Path] = {}
        for item in prepared:
            identity = (item.original.st_dev, item.original.st_ino)
            if identity in identities:
                raise ValueError(
                    tr(
                        "The files {first} and {second} are linked to the same data.",
                        first=identities[identity],
                        second=item.path,
                    )
                )
            identities[identity] = item.path
            _require_current_file(item.path, item.original, item.parent)

        for item in prepared:
            try:
                _publish_file(item.path, item.temporary, item.original, item.parent, item.digest)
            except (OSError, ValueError) as error:
                if len(paths) == 1:
                    raise
                message = f"{item.path}\n{error}"
                if changed:
                    message += "\n" + tr(
                        "Files already updated: {paths}", paths="; ".join(map(str, changed))
                    )
                raise ValueError(message) from error
            changed.append(item.path)
    return paths


def replacement_paths(
    action: ReplaceText, event: ScriptEvent | None, catalogue: SnapshotCatalogue | None
) -> tuple[Path, ...]:
    if action.location == ReplaceLocation.LOCAL:
        return (Path(action.path),)
    if action.location == ReplaceLocation.TRIGGER:
        associations = event.associations if event else ()
    elif (
        event
        and event.trigger == Trigger.SNAPSHOT_INSTALLED
        and event.snapshot_id == action.snapshot_id
    ):
        associations = event.associations
    else:
        snapshot = catalogue.get_by_id(action.snapshot_id) if catalogue else None
        if snapshot is None or snapshot.os_created != platform.system():
            raise ValueError(tr("The target snapshot is unavailable on this system."))
        associations = tuple(
            (folder.folder_id, Path(folder.original_path)) for folder in snapshot.directories
        )
    relative = relative_file_path(action.path)
    paths = tuple(
        dict.fromkeys(
            root.joinpath(*relative.parts)
            for key, root in associations
            if not action.folder_id or key == action.folder_id
        )
    )
    if not paths:
        raise ValueError(tr("The selected associated folder is unavailable."))
    if action.folder_id:
        return paths
    existing = tuple(path for path in paths if path.exists() or path.is_symlink())
    if not existing:
        raise ValueError(tr("The relative file was not found in any associated folder."))
    return existing


def _prepare_file(
    path: Path, action: ReplaceText, protected: tuple[Path, ...], cleanup: ExitStack
) -> _PreparedReplacement | None:
    if not path.is_absolute():
        raise ValueError(tr("Enter an absolute file path."))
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
    text, encoding, bom = _decode_text(original)
    updated = updated_text(text, action)
    if "\x00" in updated:
        raise ValueError(tr("The replacement contains a NUL character."))
    if updated == text:
        return
    try:
        contents = bom + updated.encode(encoding)
    except UnicodeEncodeError as error:
        raise ValueError(tr("The replacement cannot be written in the file's encoding.")) from error

    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        cleanup.callback(temporary.unlink, missing_ok=True)
        file.write(contents)
        file.flush()
        os.fsync(file.fileno())
    shutil.copystat(path, temporary, follow_symlinks=False)
    os.utime(temporary, None)
    return _PreparedReplacement(path, temporary, initial, parent, sha256(original).digest())


def _require_current_file(path: Path, initial: os.stat_result, parent: os.stat_result) -> None:
    assert_no_link_components(path)
    current = path.lstat()
    changed = tr("The target file changed while the script was running.")
    if (
        not os.path.samestat(parent, path.parent.stat())
        or not os.path.samestat(initial, current)
        or (initial.st_size, initial.st_mtime_ns, initial.st_ctime_ns)
        != (current.st_size, current.st_mtime_ns, current.st_ctime_ns)
    ):
        raise ValueError(changed)


def _publish_file(
    path: Path, temporary: Path, initial: os.stat_result, parent: os.stat_result, digest: bytes
) -> None:
    _require_current_file(path, initial, parent)
    changed = tr("The target file changed while the script was running.")

    # Move the entry aside before publishing. The final move must never overwrite
    # a file that another process creates while the original is being checked.
    recovery = Path(mkdtemp(prefix=".snappy-replacement-", dir=path.parent))
    displaced = recovery / path.name
    installed = False
    try:
        rename_and_sync(path, displaced, exclusive=True)
        captured = displaced.lstat()
        if (
            not os.path.samestat(initial, captured)
            or captured.st_mtime_ns != initial.st_mtime_ns
            or sha256(AtomicFile.read_bytes(displaced)).digest() != digest
        ):
            raise ValueError(changed)
        assert_no_link_components(path.parent)
        if not os.path.samestat(parent, path.parent.stat()):
            raise ValueError(changed)
        rename_and_sync(temporary, path, exclusive=True)
        installed = True

        # A writer may have retained an open handle to the displaced version.
        after = displaced.stat()
        if (
            after.st_mtime_ns != captured.st_mtime_ns
            or after.st_size != captured.st_size
            or after.st_ctime_ns != captured.st_ctime_ns
        ):
            raise ValueError(changed)
        displaced.unlink()
    except (OSError, ValueError) as error:
        if displaced.exists() or displaced.is_symlink():
            if not installed:
                with suppress(OSError, ValueError):
                    assert_no_link_components(path.parent)
                    if os.path.samestat(parent, path.parent.stat()):
                        rename_and_sync(displaced, path, exclusive=True)
            if displaced.exists() or displaced.is_symlink():
                preserved = tr("The previous file was preserved at {path}.", path=str(displaced))
                raise ValueError(f"{error}\n{preserved}") from error
        raise
    finally:
        if not displaced.exists() and not displaced.is_symlink():
            with suppress(FileNotFoundError):
                recovery.rmdir()


def _decode_text(contents: bytes) -> tuple[str, str, bytes]:
    detector = EncodingDetector()
    decision = detector.detect_sample(contents)
    if decision.binary:
        raise ValueError(tr("The script requires a text file."))
    encoding = decision.encoding
    bom = b""
    for marker, codec in (
        (codecs.BOM_UTF32_LE, "utf-32-le"),
        (codecs.BOM_UTF32_BE, "utf-32-be"),
        (codecs.BOM_UTF8, "utf-8"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
    ):
        if contents.startswith(marker):
            encoding, bom = codec, marker
            break
    try:
        text = contents[len(bom) :].decode(encoding)
    except UnicodeDecodeError as error:
        raise ValueError(tr("The file could not be decoded as text.")) from error
    if "\x00" in text:
        raise ValueError(tr("The script requires a text file."))
    return text, encoding, bom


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


class _ShellOutputDecoder:
    """Keep UTF-8 output intact and decode legacy console bytes when needed."""

    def __init__(self):
        self.utf8 = codecs.getincrementaldecoder("utf-8")(errors="surrogateescape")
        self.fallback = "oem" if os.name == "nt" else "cp1252"

    def decode(self, contents: bytes, *, final: bool = False) -> str:
        text = self.utf8.decode(contents, final=final)

        def decode_legacy(match: re.Match[str]) -> str:
            original = match.group().encode("utf-8", errors="surrogateescape")
            try:
                return original.decode(self.fallback)
            except UnicodeDecodeError:
                return original.decode("latin-1")

        return re.sub(r"[\udc80-\udcff]+", decode_legacy, text)


class ShellRunner:
    """Run a configured interpreter without invoking an intermediate shell."""

    def run(self, command: Command, variables: dict[str, str], directory: Path, output) -> None:
        process = QProcess()
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        if os.name == "posix":
            process.setUnixProcessParameters(QProcess.UnixProcessFlag.CreateNewSession)
        process.setWorkingDirectory(str(directory))
        environment = QProcessEnvironment.systemEnvironment()
        for name in environment.keys():
            if name.upper().startswith("SNAPPY_VAR_"):
                environment.remove(name)
        for key in command.variables:
            environment.insert(f"SNAPPY_VAR_{key}", variables[key])
        process.setProcessEnvironment(environment)
        arguments = {
            Shell.POSIX: ["-c", command.text],
            Shell.POWERSHELL: [
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                command.text,
            ],
            Shell.CMD: [],
        }
        if command.shell is Shell.CMD:
            if os.name != "nt":
                raise CommandError(tr("Command Prompt is available on Windows only."))
            process.setNativeArguments(f'/D /S /C "{command.text}"')
        process.start(command.executable, arguments[command.shell])
        if not process.waitForStarted(min(5000, command.timeout_seconds * 1000)):
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(2000)
            raise CommandError(tr("Could not start the configured shell."))

        # Wait in short intervals to forward output and enforce the per-command timeout.
        pid = process.processId()
        process.closeWriteChannel()
        decoder = _ShellOutputDecoder()
        deadline = monotonic() + command.timeout_seconds
        try:
            while process.state() != QProcess.ProcessState.NotRunning:
                if monotonic() >= deadline:
                    self._stop_tree(pid)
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

    @staticmethod
    def _stop_tree(pid: int):
        if pid <= 0:
            return
        if os.name == "posix":
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        elif os.name == "nt":
            system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
            result = subprocess.run(
                [str(system_root / "System32/taskkill.exe"), "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=5,
                check=False,
            )
            if result.returncode:
                raise CommandError(
                    tr("The command timed out and its process tree could not be stopped.")
                )

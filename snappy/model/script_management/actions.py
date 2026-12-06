"""Execute the built-in actions and run explicitly started shell commands."""

import codecs
import os
import platform
import shutil
import stat
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp

from loguru import logger
from pylizlib.core.data.text.encoding import EncodingDetector
from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.durability import rename_and_sync, sync_directory
from pylizlib.core.os.paths.identity import same_filesystem_entry
from pylizlib.core.os.paths.safety import assert_no_link_components
from pylizlib.core.os.snap import BackupType, SnapshotCatalogue

from snappy.application.i18n import tr
from snappy.domain.scripts import (
    CreateBackup,
    ReplaceLocation,
    ReplacementTarget,
    ReplaceText,
    ScriptEvent,
    Trigger,
)
from snappy.model.catalogue_commands import create_manual_backup
from snappy.model.script_management.file_publication import exchange_file
from snappy.model.script_management.replacement import (
    MAX_REPLACEMENT_SIZE,
    require_replacement_size,
    updated_text,
)
from snappy.model.script_management.storage import relative_file_path


@dataclass(frozen=True)
class _PreparedReplacement:
    path: Path
    temporary: Path
    original: os.stat_result
    parent: os.stat_result
    digest: bytes


def plan_replacement(
    action: ReplaceText, catalogue: SnapshotCatalogue
) -> tuple[ReplacementTarget, ...]:
    targets = []
    for path in replacement_paths(action, None, catalogue):
        assert_no_link_components(path)
        original = path.lstat()
        if not stat.S_ISREG(original.st_mode):
            raise ValueError(tr("The script target must be an existing regular file."))
        targets.append(ReplacementTarget(path, original, path.parent.stat()))
    return tuple(targets)


def replace_text(
    action: ReplaceText,
    event: ScriptEvent | None,
    *,
    catalogue: SnapshotCatalogue | None = None,
    protected: tuple[Path, ...] = (),
    confirmed_paths: tuple[Path, ...] | None = None,
    confirmed_targets: tuple[ReplacementTarget, ...] | None = None,
    recovery_paths: list[Path] | None = None,
) -> tuple[Path, ...]:
    paths = replacement_paths(action, event, catalogue)
    logger.debug(
        "Preparing script replacement target_count={} location={}", len(paths), action.location
    )
    if confirmed_paths is not None and set(paths) != set(confirmed_paths):
        raise ValueError(tr("The target files changed. Review the confirmation and try again."))
    targets = {target.path: target for target in confirmed_targets or ()}
    if confirmed_targets is not None and set(paths) != targets.keys():
        raise ValueError(tr("The target files changed. Review the confirmation and try again."))
    with ExitStack() as cleanup:
        prepared = []
        changed = []
        for path in paths:
            try:
                replacement = _prepare_file(path, action, protected, cleanup, targets.get(path))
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
                previous = _publish_file(
                    item.path, item.temporary, item.original, item.parent, item.digest
                )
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
            if recovery_paths is not None:
                recovery_paths.append(previous)
    logger.info("Script replacement complete changed_files={} targets={}", len(changed), len(paths))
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
    path: Path,
    action: ReplaceText,
    protected: tuple[Path, ...],
    cleanup: ExitStack,
    confirmed: ReplacementTarget | None,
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
        raise ValueError(tr("Choose a file outside Snappy’s managed directories."))
    parent = path.parent.stat()
    initial = path.lstat()
    if not stat.S_ISREG(initial.st_mode):
        raise ValueError(tr("The script target must be an existing regular file."))

    if confirmed is not None:
        _require_current_file(path, confirmed.original, confirmed.parent)
        initial, parent = confirmed.original, confirmed.parent

    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(AtomicFile.open_file(path, flags), "rb") as source:
        if not os.path.samestat(initial, os.fstat(source.fileno())):
            raise ValueError(tr("The target file changed while the script was running."))
        original = source.read(MAX_REPLACEMENT_SIZE + 1)
    require_replacement_size(len(original))
    text, encoding, bom = _decode_text(original)
    updated = updated_text(text, action)
    require_replacement_size(len(updated))
    if "\x00" in updated:
        raise ValueError(tr("The replacement contains a NUL character."))
    if updated == text:
        return
    try:
        contents = bom + updated.encode(encoding)
    except UnicodeEncodeError as error:
        raise ValueError(tr("The replacement cannot be written in the file's encoding.")) from error

    require_replacement_size(len(contents))
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        cleanup.callback(temporary.unlink, missing_ok=True)
        file.write(contents)
        file.flush()
        if os.name == "posix":
            staged = os.fstat(file.fileno())
            if (staged.st_uid, staged.st_gid) != (initial.st_uid, initial.st_gid):
                os.fchown(file.fileno(), initial.st_uid, initial.st_gid)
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


def _bounded_digest(path: Path) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(AtomicFile.open_file(path, flags), "rb") as source:
        return sha256(source.read(MAX_REPLACEMENT_SIZE + 1)).digest()


def _publish_file(
    path: Path, temporary: Path, initial: os.stat_result, parent: os.stat_result, digest: bytes
) -> Path:
    recovery = Path(mkdtemp(prefix=".snappy-replacement-", dir=path.parent))
    previous = recovery / path.name
    pending = temporary if os.name == "nt" else previous
    staged = temporary.stat()
    published = False
    try:
        if pending != temporary:
            rename_and_sync(temporary, pending, exclusive=True)
        _require_current_file(path, initial, parent)
        exchange_file(path, pending, previous)
        published = True
        captured = previous.lstat()
        if (
            os.name != "nt"
            and not stat.S_ISREG(captured.st_mode)
            and os.path.samestat(staged, path.lstat())
        ):
            logger.warning(
                "Script replacement found a different entry type; reversing the exchange"
            )
            # A directory or link raced the final check. Return it to its original name.
            exchange_file(path, pending, previous)
            published = False
            sync_directory(path.parent)
            sync_directory(recovery)
            raise ValueError(tr("The target file changed while the script was running."))
        sync_directory(path.parent)
        sync_directory(recovery)
        if (
            not os.path.samestat(initial, captured)
            or captured.st_mtime_ns != initial.st_mtime_ns
            or captured.st_size != initial.st_size
            or _bounded_digest(previous) != digest
        ):
            raise ValueError(tr("The target file changed while the script was running."))
        logger.debug("Script replacement committed with recovery copy retained")
        # Open handles in other applications still address this inode after the exchange.
        return previous
    except (OSError, ValueError) as error:
        if previous.exists() or previous.is_symlink():
            if os.path.samestat(staged, previous.lstat()):
                previous.unlink()
            else:
                if not path.exists() and not path.is_symlink():
                    try:
                        rename_and_sync(previous, path, exclusive=True)
                    except OSError:
                        pass
                    else:
                        raise error
                preserved = tr("The previous file was preserved at {path}.", path=str(previous))
                status = (
                    tr("The replacement was already published at {path}.", path=str(path))
                    if published
                    else ""
                )
                raise ValueError(
                    "\n".join(filter(None, (str(error), status, preserved)))
                ) from error
        raise
    finally:
        if not previous.exists() and not previous.is_symlink():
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
    logger.debug("Creating script backup snapshot_id={} backup_type={}", snapshot_id, backup_type)
    create_manual_backup(
        catalogue, snapshot, backup_type, expected_backup_path=catalogue.settings.backup_path
    )

"""Read and review a standalone script exchange without importing it.

An import preview contains the exact bytes reviewed by the user. Rechecking its
revision before publishing definitions detects edits made while decisions were
being made; this module never executes or writes the imported definitions.
"""

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from pylizlib.core.os.filesystem.atomic import AtomicFile

from snappy.domain import script_definitions as d
from snappy.model.script_management.serialization import deserialize_resource

MAX_EXCHANGE_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class ExchangePreview:
    """The selected path, content digest and parsed resources shown for review."""

    path: Path
    revision: str
    exchange: d.Exchange


def preview_exchange(path: Path) -> ExchangePreview:
    """Read a bounded regular JSON file and parse it without executing its contents."""
    path = Path(path).absolute()
    descriptor = AtomicFile.open_file(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(descriptor, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_EXCHANGE_BYTES:
            raise ValueError("Invalid exchange file size or type")
        data = stream.read(MAX_EXCHANGE_BYTES + 1)
        after = os.fstat(stream.fileno())
    if len(data) > MAX_EXCHANGE_BYTES:
        raise ValueError("Exchange file is too large")
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("Exchange file changed while reading")
    resource = deserialize_resource(data)
    if isinstance(resource, d.Exchange):
        exchange = resource
    elif isinstance(resource, (d.Variable, d.Command, d.Script)):
        exchange = d.Exchange(resource)
    else:
        raise ValueError("The file does not contain a shareable definition")
    return ExchangePreview(path, hashlib.sha256(data).hexdigest(), exchange)


def verify_exchange_preview(preview: ExchangePreview) -> None:
    """Reject a file changed since the user reviewed it."""
    if preview_exchange(preview.path).revision != preview.revision:
        raise ValueError("Exchange file changed after preview")


def target_revision(path: Path) -> str | None:
    """Fingerprint an existing destination, or return None for an absent file.

    This permits the caller to confirm replacing a particular observed version
    and detects changes before staging a replacement. Symlinks and special files
    are rejected; file contents are never interpreted as an exchange.
    """
    path = Path(path).absolute()
    try:
        descriptor = AtomicFile.open_file(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        if os.path.lexists(path):
            raise ValueError("Invalid export destination") from None
        return None
    digest = hashlib.sha256()
    with os.fdopen(descriptor, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("Invalid export destination")
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
        after = os.fstat(stream.fileno())
        current = path.lstat()
    if not os.path.samestat(before, current) or (before.st_size, before.st_mtime_ns) != (
        after.st_size,
        after.st_mtime_ns,
    ):
        raise ValueError("Export destination changed while reading")
    return digest.hexdigest()


def export_exchange(
    path: Path,
    exchange: d.Exchange,
    repositories_dir: Path,
    *,
    replace=False,
    expected_revision=None,
):
    """Publish a reviewed exchange atomically outside managed repository checkouts.

    Creating a new file never overwrites an entry that appears concurrently.
    Replacing an existing file requires the caller's explicit confirmation;
    AtomicFile preserves the previous contents if publication is interrupted.
    """
    import tempfile

    from pylizlib.core.os.filesystem.durability import sync_directory

    from snappy.model.script_management.serialization import serialize_resource

    path = Path(path).absolute()
    root = Path(repositories_dir).resolve()
    if path.resolve(strict=False).is_relative_to(root):
        raise ValueError("Use the repository manager for managed checkouts")
    data = serialize_resource(exchange)
    if replace:
        if expected_revision is None or target_revision(path) != expected_revision:
            raise ValueError("Export destination changed after confirmation")
        AtomicFile.write_bytes(path, data)
        return
    descriptor, temporary = tempfile.mkstemp(prefix=".snappy-export-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path, follow_symlinks=False)
        sync_directory(path.parent)
    finally:
        os.unlink(temporary)

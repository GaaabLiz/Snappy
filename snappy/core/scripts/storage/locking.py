"""Wait for a native lock used by cooperating repository operations."""

import time
from contextlib import contextmanager
from pathlib import Path

from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.paths.safety import assert_no_link_components


@contextmanager
def repository_lock(path: Path, *, timeout: float = 30):
    """Hold a sidecar lock, failing after a bounded wait for another process."""
    if timeout < 0:
        raise ValueError("Lock timeout must not be negative")
    started = time.monotonic()
    while True:
        assert_no_link_components(path)
        lock = FileLock(path)
        try:
            lock.__enter__()
            break
        except FileLockBusyError:
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                raise
            time.sleep(min(0.05, remaining))
    try:
        assert_no_link_components(path)
        yield
    finally:
        lock.__exit__(None, None, None)

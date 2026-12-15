"""Serialize Git operations on one managed Snappy checkout.

These methods are synchronous so callers can run them in a background worker.
Git output is intentionally not returned: it may contain a remote URL with
credentials. User configuration and credential helpers are inherited by Git.
"""

import re
import stat
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from pylizlib.core.os.filesystem.locking import FileLock
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.model.script_management.repository_content import RepositoryContent, read_repository

_ID = re.compile(r"[0-9a-f]{32}\Z")


class RepositoryOperationError(RuntimeError):
    """Git failed or timed out without exposing its potentially sensitive output."""


@dataclass(frozen=True)
class CheckoutStatus:
    """Validated checkout contents and whether Git sees local modifications."""

    content: RepositoryContent
    modified: bool


class RepositoryOperations:
    """Operate on a single checkout under the managed repository directory.

    A lock sidecar outside the checkout survives renames and coordinates all
    cooperating Snappy processes. The checkout directory identity is checked
    before and after each Git operation. Calls can raise FileLockBusyError if
    another process is already working on the checkout.
    """

    def __init__(self, root: Path, identity: str, git: Path, *, timeout: float = 120):
        if not _ID.fullmatch(identity):
            raise ValueError("Invalid local repository identity")
        self.root = Path(root).absolute()
        self.identity = identity
        self.path = self.root / identity
        self.git = Path(git)
        self.timeout = timeout
        assert_no_link_components(self.root)
        root_info = self.root.lstat()
        if not stat.S_ISDIR(root_info.st_mode):
            raise ValueError("Repository root must be a directory")
        self._root_identity = (root_info.st_dev, root_info.st_ino)

    def _check(self):
        assert_no_link_components(self.root)
        root_info = self.root.lstat()
        if (root_info.st_dev, root_info.st_ino) != self._root_identity:
            raise ValueError("Repository root changed")
        assert_no_link_components(self.path)
        info = self.path.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Checkout is not a directory")
        assert_no_link_components(self.path / ".git")
        if not (self.path / ".git").is_dir():
            raise ValueError("Checkout is not a Git repository")
        return (info.st_dev, info.st_ino)

    @contextmanager
    def _locked(self):
        lock_path = self.root / f".lock-{self.identity}"
        assert_no_link_components(lock_path)
        with FileLock(lock_path):
            identity = self._check()
            yield
            if self._check() != identity:
                raise ValueError("Checkout changed during operation")

    def _git(self, *args, capture=False):
        try:
            result = subprocess.run(
                [str(self.git), "-C", str(self.path), *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=self.timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            raise RepositoryOperationError("Git could not complete the operation") from None
        if result.returncode:
            raise RepositoryOperationError("Git could not complete the operation")
        return result.stdout if capture else b""

    def status(self) -> CheckoutStatus:
        """Validate the checkout and report whether it has local changes."""
        with self._locked():
            content = read_repository(self.path)
            changes = self._git("status", "--porcelain=v1", "-z", capture=True)
            return CheckoutStatus(content, bool(changes))

    def fetch(self) -> CheckoutStatus:
        """Fetch the configured remote without changing the working tree."""
        with self._locked():
            content = read_repository(self.path)
            self._git("fetch")
            changes = self._git("status", "--porcelain=v1", "-z", capture=True)
            return CheckoutStatus(content, bool(changes))

    def push(self) -> None:
        """Push using Git's configured upstream and existing credentials."""
        with self._locked():
            read_repository(self.path)
            self._git("push")

"""Serialize Git operations on one managed Snappy checkout.

These methods are synchronous so callers can run them in a background worker.
Git output is intentionally not returned: it may contain a remote URL with
credentials. User configuration and credential helpers are inherited by Git.
"""

import os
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

    def commit(self, paths: tuple[str, ...], message: str) -> None:
        """Commit selected definition files without consuming other staged changes.

        Files already staged are rejected so partial staging is never silently
        replaced. If Git cannot create the commit, newly staged selections are
        restored to their original unstaged state when possible.
        """
        if not message.strip() or "\0" in message:
            raise ValueError("A commit message is required")
        if not paths or len(set(paths)) != len(paths):
            raise ValueError("Select one or more distinct repository files")
        for path in paths:
            pieces = path.split("/")
            valid = path == "repo.json" or (
                len(pieces) == 2
                and pieces[0] in {"variables", "commands", "scripts"}
                and pieces[1] not in {"", ".", ".."}
                and pieces[1].endswith(".json")
                and "\\" not in pieces[1]
            )
            if not valid or "\0" in path:
                raise ValueError("Selected file is outside the repository definitions")
        with self._locked():
            read_repository(self.path)
            staged = set(
                self._git(
                    "diff", "--cached", "--no-renames", "--name-only", "-z", capture=True
                ).split(b"\0")
            )
            if any(os.fsencode(path) in staged for path in paths):
                raise ValueError("A selected file already has staged changes")
            try:
                self._git("rev-parse", "--verify", "HEAD")
                has_head = True
            except RepositoryOperationError:
                has_head = False
            self._git("--literal-pathspecs", "add", "-A", "--", *paths)
            try:
                self._git("--literal-pathspecs", "commit", "--only", "-m", message, "--", *paths)
            except RepositoryOperationError:
                if has_head:
                    self._git("--literal-pathspecs", "reset", "-q", "HEAD", "--", *paths)
                else:
                    self._git(
                        "--literal-pathspecs",
                        "rm",
                        "--cached",
                        "-q",
                        "--ignore-unmatch",
                        "--",
                        *paths,
                    )
                raise

    def push(self) -> None:
        """Push using Git's configured upstream and existing credentials."""
        with self._locked():
            read_repository(self.path)
            self._git("push")

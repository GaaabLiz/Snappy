"""Serialize Git operations on one managed Snappy checkout.

These methods are synchronous so callers can run them in a background worker.
Git output is intentionally not returned: it may contain a remote URL with
credentials. User configuration and credential helpers are inherited by Git.
"""

import hashlib
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.durability import sync_directory
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.model.script_management.repository_content import (
    RepositoryContent,
    _portable_name,
    read_repository,
)
from snappy.model.script_management.repository_journal import recover_repository
from snappy.model.script_management.repository_lock import repository_lock

_ID = re.compile(r"[0-9a-f]{32}\Z")


class RepositoryOperationError(RuntimeError):
    """Git failed or timed out without exposing its potentially sensitive output."""


class RepositoryConflictError(RepositoryOperationError):
    """The repository needs manual integration before synchronization."""


class RepositoryPushUncertainError(RepositoryOperationError):
    """Git did not confirm the push; the remote may still have received commits."""


class RepositoryPushStatusError(RepositoryOperationError):
    """Git confirmed the push, but the following local refresh failed."""


@dataclass(frozen=True)
class ChangedFile:
    """One changed path and whether its index has only part of its changes."""

    path: str
    staged: bool
    partially_staged: bool = False


@dataclass(frozen=True)
class CheckoutStatus:
    """Validated checkout contents and whether Git sees local modifications."""

    content: RepositoryContent
    modified: bool
    branch: str
    remote_configured: bool
    files: tuple[ChangedFile, ...]
    remote_counts: tuple[int, int, int] | None = None
    ahead_behind: tuple[int, int] | None = None
    remote_unavailable: bool = False


@dataclass(frozen=True)
class RemovalPreview:
    """The checkout state reviewed before a destructive local removal.

    ``local_only_commits`` compares local refs with cached remote-tracking refs;
    it does not prove that the real remote is reachable or up to date. The
    fingerprint contains hashes, never the contents of definitions or URLs.
    """

    identity: str
    path: Path
    files: tuple[ChangedFile, ...]
    local_only_commits: int
    remote_configured: bool
    fingerprint: str
    directory_identity: tuple[int, int]


class RepositoryOperations:
    """Operate on a single checkout under the managed repository directory.

    A lock sidecar outside the checkout survives renames and coordinates all
    cooperating Snappy processes. The checkout directory identity is checked
    before and after each Git operation. Calls can raise FileLockBusyError if
    another process is already working on the checkout.
    """

    def __init__(
        self,
        root: Path,
        identity: str,
        git: Path,
        *,
        timeout: float = 120,
        lock_timeout: float = 30,
    ):
        if not _ID.fullmatch(identity):
            raise ValueError("Invalid local repository identity")
        self.root = Path(root).absolute()
        self.identity = identity
        self.path = self.root / identity
        self.git = Path(git)
        self.timeout = timeout
        self.lock_timeout = lock_timeout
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
        marker = self.root / f".detached-{self.identity}"
        assert_no_link_components(marker)
        if marker.exists():
            raise ValueError("Repository is disconnected")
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
        with repository_lock(lock_path, timeout=self.lock_timeout):
            identity = self._check()

            def check_identity():
                if self._check() != identity:
                    raise ValueError("Checkout changed during operation")

            recover_repository(self.root, self.identity, check_identity)
            yield
            if self._check() != identity:
                raise ValueError("Checkout changed during operation")

    def _git(
        self, *args, capture=False, env=None, output=None, input_data=None, merge_preview=False
    ):
        try:
            result = subprocess.run(
                [str(self.git), "-C", str(self.path), *args],
                stdin=subprocess.DEVNULL if input_data is None else None,
                input=input_data,
                stdout=output
                if output is not None
                else (subprocess.PIPE if capture else subprocess.DEVNULL),
                stderr=subprocess.DEVNULL,
                timeout=self.timeout,
                check=False,
                env=env,
            )
        except (OSError, subprocess.SubprocessError):
            raise RepositoryOperationError("Git could not complete the operation") from None
        if merge_preview and result.returncode == 1:
            raise RepositoryConflictError("The local and remote changes conflict")
        if result.returncode:
            raise RepositoryOperationError("Git could not complete the operation")
        return result.stdout if capture else b""

    def _status_unlocked(self) -> CheckoutStatus:
        content = read_repository(self.path)
        changes = self._git("status", "--porcelain=v1", "-z", capture=True)
        try:
            raw_branch = self._git("symbolic-ref", "--short", "HEAD", capture=True)
            branch = raw_branch.decode("utf-8", errors="replace").strip()[:160]
        except RepositoryOperationError:
            branch = ""
        # Do not expose remote URLs: they may contain credentials or tokens.
        remote_configured = bool(self._git("remote", capture=True).strip())

        def paths(*args):
            return {
                os.fsdecode(item)
                for item in self._git(*args, "-z", capture=True).split(b"\0")
                if item
            }

        staged = paths("diff", "--cached", "--no-renames", "--name-only")
        unstaged = paths("diff", "--no-renames", "--name-only")
        untracked = paths("ls-files", "--others", "--exclude-standard")
        files = tuple(
            ChangedFile(path, path in staged, path in staged and path in (unstaged | untracked))
            for path in sorted(staged | unstaged | untracked)
        )
        return CheckoutStatus(content, bool(changes), branch, remote_configured, files)

    def status(self) -> CheckoutStatus:
        """Validate the checkout and report branch, remote presence and changes."""
        with self._locked():
            return self._status_unlocked()

    def fetch(self) -> CheckoutStatus:
        """Fetch the configured remote without changing the working tree."""
        with self._locked():
            read_repository(self.path)
            self._git("fetch")
            return self._status_unlocked()

    def _commit_id(self, ref: str) -> str:
        value = self._git("rev-parse", "--verify", ref, capture=True).strip()
        try:
            identity = value.decode("ascii")
        except UnicodeDecodeError:
            raise RepositoryOperationError("Git could not inspect the branch") from None
        if not re.fullmatch(r"[0-9a-f]{40,64}", identity):
            raise RepositoryOperationError("Git could not inspect the branch")
        return identity

    def _require_no_integration(self) -> None:
        for marker in (
            "MERGE_HEAD",
            "CHERRY_PICK_HEAD",
            "REVERT_HEAD",
            "rebase-merge",
            "rebase-apply",
            "sequencer",
        ):
            if (self.path / ".git" / marker).exists():
                raise RepositoryConflictError("A Git integration is already in progress")
        if self._git("ls-files", "--unmerged", "-z", capture=True):
            raise RepositoryConflictError("The index contains unresolved conflicts")

    def _require_clean_checkout(self) -> None:
        self._require_no_integration()
        changes = self._git(
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
            "--ignored=matching",
            capture=True,
        )
        if changes:
            raise RepositoryOperationError("The checkout has local changes")

    def pull(self) -> CheckoutStatus:
        """Fetch and apply only a validated, clean, fast-forward update.

        Incoming tracked files are examined as Git objects before checkout.
        A dirty working tree, ongoing integration or divergent branch is left
        unchanged for the user to resolve externally.
        """
        with self._locked():
            read_repository(self.path)
            self._require_clean_checkout()
            original = self._commit_id("HEAD^{commit}")
            self._git("fetch")
            incoming = self._commit_id("@{upstream}^{commit}")
            try:
                self._git("merge-base", "--is-ancestor", original, incoming)
            except RepositoryOperationError:
                raise RepositoryOperationError("The remote branch is not a fast-forward") from None
            with tempfile.TemporaryDirectory(prefix=".preview-", dir=self.root) as temporary:
                self._validate_git_tree(incoming, Path(temporary))
            if self._commit_id("HEAD^{commit}") != original:
                raise RepositoryOperationError("The branch changed during validation")
            if self._commit_id("@{upstream}^{commit}") != incoming:
                raise RepositoryOperationError("The remote branch changed during validation")
            self._require_clean_checkout()
            self._git("merge", "--ff-only", "--no-overwrite-ignore", incoming)
            return self._status_unlocked()

    def _validate_commit_tree(self, paths: tuple[str, ...], has_head: bool) -> str:
        """Validate the tree Git would commit, without changing the real index."""
        with tempfile.TemporaryDirectory(prefix=".preview-", dir=self.root) as temporary:
            preview = Path(temporary)
            environment = os.environ.copy()
            environment["GIT_INDEX_FILE"] = str(preview / "index")
            if has_head:
                self._git("read-tree", "HEAD", env=environment)
            else:
                self._git("read-tree", "--empty", env=environment)
            self._git("--literal-pathspecs", "add", "-A", "--", *paths, env=environment)
            tree = self._git("write-tree", capture=True, env=environment).strip().decode("ascii")
            if not re.fullmatch(r"[0-9a-f]{40,64}", tree):
                raise RepositoryOperationError("Git could not inspect the proposed commit")
            self._validate_git_tree(tree, preview)
            return tree

    def _validate_git_tree(self, tree: str, preview: Path) -> RepositoryContent:
        """Validate the exact tracked Git objects before publication."""
        entries = self._git("ls-tree", "-r", "-z", tree, capture=True).split(b"\0")
        entries = [item for item in entries if item]
        if len(entries) > 10_000:
            raise ValueError("Proposed repository has too many files")
        objects = []
        expected = {}
        for entry in entries:
            header, separator, raw_name = entry.partition(b"\t")
            parts = header.split(b" ")
            if not separator or len(parts) != 3 or parts[0] not in (b"100644", b"100755"):
                raise ValueError("Links and submodules are not allowed in repositories")
            try:
                name = raw_name.decode("utf-8")
            except UnicodeDecodeError as error:
                raise ValueError("Invalid file in proposed commit") from error
            path = PurePosixPath(name)
            valid = name == "repo.json" or (
                len(path.parts) == 2
                and path.parts[0] in {"variables", "commands", "scripts"}
                and path.parts[1].endswith(".json")
            )
            if not valid or path.as_posix() != name:
                raise ValueError("Invalid file in proposed commit")
            _portable_name(path.parts[-1])
            expected[name] = parts[2].decode("ascii")
            objects.append(parts[2])
        if objects:
            sizes = self._git(
                "cat-file",
                "--batch-check=%(objectsize)",
                capture=True,
                input_data=b"\n".join(objects) + b"\n",
            ).splitlines()
            if len(sizes) != len(objects) or not all(item.isdigit() for item in sizes):
                raise RepositoryOperationError("Git could not inspect the proposed commit")
            numbers = [int(item) for item in sizes]
            if any(size > 8 * 1024 * 1024 for size in numbers) or sum(numbers) > 64 * 1024 * 1024:
                raise ValueError("Proposed repository is too large to validate")
        archive = preview / "contents.tar"
        with archive.open("wb") as output:
            self._git("archive", "--format=tar", tree, output=output)
        contents = preview / "contents"
        contents.mkdir()
        total = 0
        with tarfile.open(archive, "r:") as source:
            for member in source:
                name = PurePosixPath(member.name)
                if (
                    name.is_absolute()
                    or not name.parts
                    or any(part in ("", ".", "..") for part in name.parts)
                ):
                    raise ValueError("Invalid file in proposed commit")
                allowed_dirs = {"variables", "commands", "scripts"}
                if member.isdir():
                    if len(name.parts) != 1 or name.parts[0] not in allowed_dirs:
                        raise ValueError("Unexpected directory in proposed commit")
                    destination = contents / name.parts[0]
                    destination.mkdir(parents=True, exist_ok=True)
                    continue
                valid_file = name.parts == ("repo.json",) or (
                    len(name.parts) == 2
                    and name.parts[0] in allowed_dirs
                    and name.parts[1].endswith(".json")
                )
                if not valid_file or not member.isfile() or member.size > 8 * 1024 * 1024:
                    raise ValueError("Invalid file in proposed commit")
                _portable_name(name.parts[-1])
                object_id = expected.pop(member.name, None)
                if object_id is None or len(object_id) not in (40, 64):
                    raise ValueError("Archive does not match the proposed commit")
                algorithm = "sha1" if len(object_id) == 40 else "sha256"
                digest = hashlib.new(algorithm)
                digest.update(f"blob {member.size}\0".encode("ascii"))
                destination = contents.joinpath(*name.parts)
                total += member.size
                if total > 64 * 1024 * 1024:
                    raise ValueError("Proposed repository is too large to validate")
                destination.parent.mkdir(parents=True, exist_ok=True)
                stream = source.extractfile(member)
                if stream is None:
                    raise ValueError("Invalid file in proposed commit")
                with stream, destination.open("xb") as output:
                    while chunk := stream.read(1024 * 1024):
                        digest.update(chunk)
                        output.write(chunk)
                if digest.hexdigest() != object_id:
                    raise ValueError("Archive does not match the proposed commit")
        if expected:
            raise ValueError("Archive does not match the proposed commit")
        return read_repository(contents)

    def commit(self, paths: tuple[str, ...], message: str) -> None:
        """Commit selected definition files without consuming other staged changes.

        Files staged only in part are rejected so their index contents are
        never silently replaced. If Git cannot create the commit, only newly
        staged selections are restored to their original unstaged state.
        """
        with self._locked():
            self._commit_unlocked(paths, message)

    @staticmethod
    def _validate_commit_selection(paths: tuple[str, ...], message: str) -> None:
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

    def _commit_unlocked(self, paths: tuple[str, ...], message: str) -> None:
        self._validate_commit_selection(paths, message)
        read_repository(self.path)

        def changed(*args):
            return set(self._git(*args, "-z", capture=True).split(b"\0"))

        staged = changed("diff", "--cached", "--no-renames", "--name-only")
        unstaged = changed("diff", "--no-renames", "--name-only")
        untracked = changed("ls-files", "--others", "--exclude-standard")
        if any(os.fsencode(path) in staged & (unstaged | untracked) for path in paths):
            raise ValueError("A selected file is only partially staged")
        newly_staged = tuple(path for path in paths if os.fsencode(path) not in staged)
        try:
            self._git("rev-parse", "--verify", "HEAD")
            has_head = True
        except RepositoryOperationError:
            has_head = False
        self._validate_commit_tree(paths, has_head)
        if newly_staged:
            self._git("--literal-pathspecs", "add", "-A", "--", *newly_staged)
        try:
            self._git("--literal-pathspecs", "commit", "--only", "-m", message, "--", *paths)
        except RepositoryOperationError:
            if newly_staged:
                if has_head:
                    self._git("--literal-pathspecs", "reset", "-q", "HEAD", "--", *newly_staged)
                else:
                    self._git(
                        "--literal-pathspecs",
                        "rm",
                        "--cached",
                        "-q",
                        "--ignore-unmatch",
                        "--",
                        *newly_staged,
                    )
            raise

    def _fetch_sync_target(self, branch: str) -> tuple[str, str, str | None]:
        ref = f"refs/heads/{branch}"
        configured = (
            self._git(
                "for-each-ref",
                "--format=%(upstream:remotename)%09%(upstream:remoteref)",
                ref,
                capture=True,
            )
            .decode(errors="replace")
            .rstrip("\n")
            .split("\t")
        )
        tracked = len(configured) == 2 and all(configured)
        if tracked:
            remote, destination = configured
            if remote == "." or not destination.startswith("refs/heads/"):
                raise RepositoryOperationError("The upstream is not a remote branch")
        else:
            if b"origin" not in self._git("remote", capture=True).splitlines():
                raise RepositoryOperationError("No origin or upstream is configured")
            remote, destination = "origin", ref
        branches = self._git("ls-remote", "--refs", "--", remote, destination, capture=True)
        if not branches.strip():
            if tracked:
                raise RepositoryOperationError("The tracked remote branch no longer exists")
            default = self._git("ls-remote", "--symref", "--", remote, "HEAD", capture=True)
            match = re.search(rb"^ref: (refs/heads/[^\t\n]+)\tHEAD$", default, re.MULTILINE)
            if match is None:
                if self._git("ls-remote", "--heads", "--", remote, capture=True).strip():
                    raise RepositoryOperationError("The remote has no default branch")
                return remote, destination, None
            destination = os.fsdecode(match.group(1))
        # FETCH_HEAD identifies exactly what was fetched, including with custom refspecs.
        self._git("fetch", "--no-tags", "--", remote, destination)
        return remote, destination, self._commit_id("FETCH_HEAD^{commit}")

    def _head_commit(self) -> str | None:
        try:
            return self._commit_id("HEAD^{commit}")
        except RepositoryOperationError:
            branch = self._git("symbolic-ref", "HEAD", capture=True).decode().strip()
            if self._git("for-each-ref", "--format=%(objectname)", branch, capture=True).strip():
                raise
            return None

    def _summarize_remote(self, status, incoming: str | None) -> CheckoutStatus:
        if incoming is None:
            return replace(status, remote_counts=(0, 0, 0))
        with tempfile.TemporaryDirectory(prefix=".preview-", dir=self.root) as temporary:
            content = self._validate_git_tree(incoming, Path(temporary))
        head = self._head_commit()
        revisions = f"{head}...{incoming}" if head else incoming
        if head:
            counts = self._git(
                "rev-list", "--left-right", "--count", revisions, capture=True
            ).split()
            ahead_behind = tuple(map(int, counts))
        else:
            ahead_behind = (0, int(self._git("rev-list", "--count", revisions, capture=True)))
        return replace(
            status,
            remote_counts=(len(content.variables), len(content.commands), len(content.scripts)),
            ahead_behind=ahead_behind,
        )

    def overview(self) -> CheckoutStatus:
        """Read local status and the fetched upstream without changing checked-out files."""
        with self._locked():
            self._require_no_integration()
            status = self._status_unlocked()
            if not status.remote_configured or not status.branch:
                return status
            try:
                _, _, incoming = self._fetch_sync_target(status.branch)
                return self._summarize_remote(status, incoming)
            except (RepositoryOperationError, ValueError):
                return replace(status, remote_unavailable=True)

    def synchronize(self) -> CheckoutStatus:
        """Preflight integration, then commit, integrate and publish with Git."""
        message = "chore: synchronize Snappy repository"
        with self._locked():
            self._require_no_integration()
            status = self._status_unlocked()
            if not status.branch:
                raise RepositoryOperationError("Cannot synchronize a detached checkout")
            original = self._head_commit()
            remote, destination, incoming = self._fetch_sync_target(status.branch)
            if incoming and original is None:
                raise RepositoryConflictError("The remote was initialized independently")
            paths = tuple(item.path for item in status.files)
            candidate = original
            if paths:
                if any(item.partially_staged for item in status.files):
                    raise RepositoryOperationError("A selected file is only partially staged")
                self._validate_commit_selection(paths, message)
                tree = self._validate_commit_tree(paths, original is not None)
                if incoming and incoming != original:
                    candidate = (
                        self._git("commit-tree", tree, "-p", original, "-m", message, capture=True)
                        .decode("ascii")
                        .strip()
                    )
            merged_tree = None
            if incoming and incoming != original:
                history = self._git(
                    "rev-list", "--left-right", "--count", f"{candidate}...{incoming}", capture=True
                ).split()
                ahead, behind = map(int, history)
                if ahead and behind:
                    merged_tree = (
                        self._git(
                            "merge-tree",
                            "--write-tree",
                            candidate,
                            incoming,
                            capture=True,
                            merge_preview=True,
                        )
                        .splitlines()[0]
                        .decode("ascii")
                    )
                if behind:
                    with tempfile.TemporaryDirectory(prefix=".preview-", dir=self.root) as tmp:
                        try:
                            self._validate_git_tree(merged_tree or incoming, Path(tmp))
                        except ValueError as error:
                            raise RepositoryConflictError(str(error)) from error
            else:
                ahead, behind = 0, 0
            if self._head_commit() != original:
                raise RepositoryOperationError("The branch changed during validation")
            if status.files != self._status_unlocked().files:
                raise RepositoryOperationError("The checkout changed during validation")
            self._require_no_integration()
            if paths:
                if self._validate_commit_tree(paths, original is not None) != tree:
                    raise RepositoryOperationError("The checkout changed during validation")
                self._commit_unlocked(paths, message)
            self._require_clean_checkout()
            if behind:
                head = self._commit_id("HEAD^{commit}")
                if paths and self._commit_id("HEAD^{tree}") != tree:
                    raise RepositoryOperationError("The committed files changed during validation")
                target = incoming
                if merged_tree is not None:
                    target = (
                        self._git(
                            "commit-tree",
                            merged_tree,
                            "-p",
                            head,
                            "-p",
                            incoming,
                            "-m",
                            "Merge remote Snappy definitions",
                            capture=True,
                        )
                        .decode("ascii")
                        .strip()
                    )
                self._git("merge", "--ff-only", "--no-overwrite-ignore", target)
            current = self._commit_id("HEAD^{commit}")
            if current != incoming:
                try:
                    self._git("push", "--set-upstream", "--", remote, f"HEAD:{destination}")
                except RepositoryOperationError:
                    raise RepositoryPushUncertainError(
                        "Push not confirmed; inspect the remote before retrying"
                    ) from None
            try:
                return self._summarize_remote(self._status_unlocked(), current)
            except (RepositoryOperationError, ValueError, OSError):
                raise RepositoryPushStatusError(
                    "Synchronization completed; status refresh failed"
                ) from None

    def _removal_preview_unlocked(self) -> RemovalPreview:
        directory_identity = self._check()
        status = self._status_unlocked()
        digest = hashlib.sha256()
        for args in (
            (
                "status",
                "--porcelain=v2",
                "--branch",
                "-z",
                "--untracked-files=all",
                "--ignored=matching",
            ),
            ("diff", "--cached", "--binary", "--no-ext-diff"),
            ("for-each-ref", "--format=%(refname) %(objectname)"),
            ("remote", "-v"),
        ):
            data = self._git(*args, capture=True)
            digest.update(len(data).to_bytes(8, "big"))
            digest.update(data)
        for directory in (
            self.path,
            *(self.path / kind for kind in ("variables", "commands", "scripts")),
        ):
            if not directory.exists():
                continue
            for path in sorted(directory.iterdir()):
                if path.is_dir() or path.name == ".git":
                    continue
                assert_no_link_components(path)
                descriptor = AtomicFile.open_file(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
                with os.fdopen(descriptor, "rb") as stream:
                    before = os.fstat(stream.fileno())
                    if not stat.S_ISREG(before.st_mode):
                        raise ValueError("Invalid file in checkout")
                    name = path.relative_to(self.path).as_posix().encode("utf-8")
                    digest.update(len(name).to_bytes(8, "big"))
                    digest.update(name)
                    digest.update(before.st_size.to_bytes(8, "big"))
                    while chunk := stream.read(1024 * 1024):
                        digest.update(chunk)
                    after = os.fstat(stream.fileno())
                    assert_no_link_components(path)
                    current = path.lstat()
                    if (before.st_dev, before.st_ino) != (current.st_dev, current.st_ino) or (
                        before.st_size,
                        before.st_mtime_ns,
                    ) != (after.st_size, after.st_mtime_ns):
                        raise ValueError("Checkout changed during inspection")
        count = self._git(
            "rev-list", "--count", "--all", "--not", "--remotes", capture=True
        ).strip()
        if not count.isdigit():
            raise RepositoryOperationError("Git could not inspect local commits")
        return RemovalPreview(
            self.identity,
            self.path,
            status.files,
            int(count),
            status.remote_configured,
            digest.hexdigest(),
            directory_identity,
        )

    def preview_removal(self) -> RemovalPreview:
        """Capture the state the user must review before deleting a checkout."""
        with self._locked():
            return self._removal_preview_unlocked()

    def remove_checkout(self, preview: RemovalPreview) -> None:
        """Remove a checkout only if it still matches the reviewed preview.

        Registry and checkout locks serialize cooperating Snappy processes. A
        platform without symlink-resistant tree deletion is refused. A failure
        during deletion can leave a partially removed directory and is reported.
        """
        if preview.identity != self.identity or preview.path != self.path:
            raise ValueError("Removal preview belongs to another checkout")
        if not shutil.rmtree.avoids_symlink_attacks:
            raise RepositoryOperationError("Safe checkout removal is unavailable on this platform")
        with repository_lock(self.root / ".registry.lock", timeout=self.lock_timeout):
            with repository_lock(self.root / f".lock-{self.identity}", timeout=self.lock_timeout):
                identity = self._check()

                def check_identity():
                    if self._check() != identity:
                        raise ValueError("Checkout changed during operation")

                recover_repository(self.root, self.identity, check_identity)
                current = self._removal_preview_unlocked()
                if current != preview:
                    raise RepositoryOperationError("Checkout changed; review removal again")
                try:
                    shutil.rmtree(self.path)
                except OSError:
                    raise RepositoryOperationError(
                        "Checkout removal was incomplete; some files may have been removed"
                    ) from None
                try:
                    sync_directory(self.root)
                except OSError:
                    raise RepositoryOperationError(
                        "Checkout was removed, but filesystem durability could not be confirmed"
                    ) from None

    def configure_remote(self, remote: str) -> CheckoutStatus:
        """Add or replace the origin URL without displaying it in errors or logs."""
        if not remote.strip() or "\0" in remote:
            raise ValueError("A remote URL is required")
        with self._locked():
            read_repository(self.path)
            names = self._git("remote", capture=True).splitlines()
            if b"origin" in names:
                self._git("remote", "set-url", "--", "origin", remote)
            else:
                self._git("remote", "add", "--", "origin", remote)
            return self._status_unlocked()

    def push(self) -> None:
        """Push using Git's configured upstream and existing credentials."""
        with self._locked():
            read_repository(self.path)
            # A checkout created in Snappy has no upstream until its first push.
            # Keep existing tracking configuration, and otherwise publish the
            # current branch to origin while establishing its tracking branch.
            branch = self._git("symbolic-ref", "--quiet", "--short", "HEAD", capture=True).strip()
            if not branch:
                raise RepositoryOperationError("Cannot push a detached checkout")
            upstream = self._git(
                "for-each-ref",
                "--format=%(upstream)",
                f"refs/heads/{os.fsdecode(branch)}",
                capture=True,
            ).strip()
            arguments = ("push",) if upstream else ("push", "--set-upstream", "origin", "HEAD")
            try:
                self._git(*arguments)
            except RepositoryOperationError:
                raise RepositoryPushUncertainError(
                    "Push not confirmed; inspect the remote before retrying"
                ) from None

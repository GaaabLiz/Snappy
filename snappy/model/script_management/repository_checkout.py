"""Create validated, isolated Git checkouts for shareable script definitions.

Each setup uses a private staging directory. A checkout becomes visible under
its local random ID only after Git succeeds and all Snappy content is valid.
No script or command from the checkout is executed during this process.
"""

import os
import re
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.durability import rename_and_sync, sync_directory
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain.script_definitions import Repository
from snappy.model.script_management.repository_content import RepositoryContent, read_repository
from snappy.model.script_management.repository_journal import recover_repository
from snappy.model.script_management.repository_lock import repository_lock
from snappy.model.script_management.serialization import serialize_resource


class RepositorySetupError(RuntimeError):
    """Git setup failed; error text deliberately excludes Git output and URLs."""


class RemoteRepositoryNotInitializedError(RepositorySetupError):
    """A non-empty remote has no Snappy repository metadata."""

    def __init__(self):
        super().__init__("Remote repository contains files but has no repo.json")


class RemoteRepositoryHasNoDefaultBranchError(RepositorySetupError):
    """A remote has branches but does not identify a usable default branch."""

    def __init__(self):
        super().__init__("Remote repository has branches but no default branch")


class RepositoryPublishedError(RepositorySetupError):
    """The checkout is visible, but its directory flush could not be confirmed."""

    def __init__(self, identity: str, path: Path):
        super().__init__("Checkout published, but filesystem durability could not be confirmed")
        self.identity = identity
        self.path = path


@dataclass(frozen=True)
class CreatedCheckout:
    """A published checkout's local identity and validated contents."""

    identity: str
    path: Path
    content: RepositoryContent


@dataclass(frozen=True)
class CheckoutIssue:
    """A managed checkout that could not be read or is currently in use."""

    identity: str
    reason: str


@dataclass(frozen=True)
class CheckoutList:
    """Ready checkouts and unavailable identities from one registry scan."""

    ready: tuple[CreatedCheckout, ...]
    issues: tuple[CheckoutIssue, ...]


def _retry_readonly_cleanup(operation, path, error):
    """Retry removal of read-only Git objects in unpublished Windows clones."""
    if os.name != "nt" or not isinstance(error, PermissionError) or operation is not os.unlink:
        raise error
    if not stat.S_ISREG(Path(path).lstat().st_mode):
        raise error
    os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    operation(path)


def _repository_name(remote: str) -> str:
    """Derive a usable display name from an HTTPS, SSH, or local Git remote."""
    parsed = urlsplit(remote)
    source = parsed.path if parsed.scheme else remote
    if not parsed.scheme and ":" in source and "@" in source.split(":", 1)[0]:
        source = source.split(":", 1)[1]
    name = source.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    if name.endswith(".git"):
        name = name[:-4]
    name = name.strip()
    if not name:
        raise RepositorySetupError("Could not determine the repository name from the remote")
    return name


class RepositoryCheckout:
    """Prepare checkouts below an existing managed ``repositories`` directory.

    Git must already have been verified by the library's executable discovery.
    Setup is synchronous and must be called from a worker rather than the UI.
    The registry lock coordinates setup with other cooperating instances.
    """

    def __init__(self, root: Path, git: Path, *, timeout: float = 120, lock_timeout: float = 30):
        self.root = Path(root).absolute()
        self.git = Path(git)
        self.timeout = timeout
        self.lock_timeout = lock_timeout
        assert_no_link_components(self.root)
        info = self.root.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Repository root must be a directory")
        self._identity = (info.st_dev, info.st_ino)

    def _check_root(self):
        assert_no_link_components(self.root)
        info = self.root.lstat()
        if not stat.S_ISDIR(info.st_mode) or (info.st_dev, info.st_ino) != self._identity:
            raise ValueError("Repository root changed")

    def _git(self, *args, capture=False):
        try:
            result = subprocess.run(
                [str(self.git), *map(str, args)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=self.timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            raise RepositorySetupError("Git could not complete repository setup") from None
        if result.returncode:
            raise RepositorySetupError("Git could not complete repository setup")
        return result.stdout if capture else None

    def list_checkouts(self) -> CheckoutList:
        """Read valid registered checkouts, reporting busy or invalid entries."""
        self._check_root()
        ready = []
        issues = []
        with FileLock(self.root / ".registry.lock"):
            self._check_root()
            for path in sorted(self.root.iterdir()):
                if not re.fullmatch(r"[0-9a-f]{32}", path.name):
                    continue
                try:
                    marker = self.root / f".detached-{path.name}"
                    assert_no_link_components(marker)
                    if marker.exists():
                        if not stat.S_ISREG(marker.lstat().st_mode):
                            raise ValueError("Invalid detached marker")
                        continue
                    assert_no_link_components(path)
                    lock_path = self.root / f".lock-{path.name}"
                    assert_no_link_components(lock_path)
                    with FileLock(lock_path):
                        git_dir = path / ".git"
                        assert_no_link_components(git_dir)
                        if not git_dir.is_dir():
                            raise ValueError("Missing Git metadata")
                        info = path.lstat()
                        checkout_identity = (info.st_dev, info.st_ino)

                        def check_identity():
                            self._check_root()
                            assert_no_link_components(path)
                            current = path.lstat()
                            if (current.st_dev, current.st_ino) != checkout_identity:
                                raise ValueError("Checkout changed during recovery")

                        recover_repository(self.root, path.name, check_identity)
                        content = read_repository(path)
                        self._check_root()
                        ready.append(CreatedCheckout(path.name, path, content))
                except FileLockBusyError:
                    issues.append(CheckoutIssue(path.name, "busy"))
                except (OSError, ValueError, RuntimeError):
                    issues.append(CheckoutIssue(path.name, "invalid"))
        return CheckoutList(tuple(ready), tuple(issues))

    def disconnect(self, identity: str) -> Path:
        """Hide a checkout from Snappy without removing its local contents.

        The marker is outside the Git working tree. Registry and checkout locks
        prevent a concurrent Snappy operation from publishing during removal.
        """
        if not re.fullmatch(r"[0-9a-f]{32}", identity):
            raise ValueError("Invalid local repository identity")
        self._check_root()
        registry = self.root / ".registry.lock"
        checkout_lock = self.root / f".lock-{identity}"
        with repository_lock(registry, timeout=self.lock_timeout):
            with repository_lock(checkout_lock, timeout=self.lock_timeout):
                self._check_root()
                path = self.root / identity
                assert_no_link_components(path)
                info = path.lstat()
                if not stat.S_ISDIR(info.st_mode):
                    raise ValueError("Checkout is not a directory")
                checkout_identity = (info.st_dev, info.st_ino)

                def check_identity():
                    self._check_root()
                    assert_no_link_components(path)
                    current = path.lstat()
                    if (current.st_dev, current.st_ino) != checkout_identity:
                        raise ValueError("Checkout changed during recovery")

                recover_repository(self.root, identity, check_identity)
                marker = self.root / f".detached-{identity}"
                assert_no_link_components(marker)
                descriptor = AtomicFile.open_file(
                    marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
                )
                with os.fdopen(descriptor, "wb") as stream:
                    stream.flush()
                    os.fsync(stream.fileno())
                sync_directory(self.root)
                return path

    def create(self, metadata: Repository, remote: str = "") -> CreatedCheckout:
        """Initialize a local checkout, optionally setting an origin remote."""
        data = serialize_resource(metadata)

        def setup(stage):
            self._git("init", "--quiet", "--", stage)
            self._git("-C", stage, "config", "--local", "core.autocrlf", "false")
            if remote:
                self._git("-C", stage, "remote", "add", "--", "origin", remote)
            with (stage / "repo.json").open("xb") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())

        return self._publish(setup)

    def clone(
        self, remote: str, *, name: str | None = None, description: str = ""
    ) -> CreatedCheckout:
        """Clone a Snappy repository or initialize metadata in an empty remote."""
        remote = remote.strip()
        name = name.strip() if name else None
        if not remote:
            raise ValueError("A remote is required")

        def setup(stage):
            self._git("clone", "--quiet", "--config", "core.autocrlf=false", "--", remote, stage)
            remote_refs = self._git(
                "-C",
                stage,
                "for-each-ref",
                "--format=%(refname)",
                "refs/remotes/origin",
                capture=True,
            ).splitlines()
            remote_branches = {ref for ref in remote_refs if ref != b"refs/remotes/origin/HEAD"}
            default_branch = self._git(
                "-C",
                stage,
                "for-each-ref",
                "--format=%(symref)",
                "refs/remotes/origin/HEAD",
                capture=True,
            ).strip()
            if remote_branches and default_branch not in remote_branches:
                raise RemoteRepositoryHasNoDefaultBranchError()
            metadata_path = stage / "repo.json"
            if metadata_path.exists() or metadata_path.is_symlink():
                return
            if any(item.name != ".git" for item in stage.iterdir()):
                raise RemoteRepositoryNotInitializedError()
            now = datetime.now(timezone.utc)
            metadata = Repository(name or _repository_name(remote), now, now, description)
            with metadata_path.open("xb") as output:
                output.write(serialize_resource(metadata))
                output.flush()
                os.fsync(output.fileno())
            sync_directory(stage)

        return self._publish(setup)

    def _publish(self, setup):
        self._check_root()
        lock_path = self.root / ".registry.lock"
        assert_no_link_components(lock_path)
        with repository_lock(lock_path, timeout=self.lock_timeout):
            self._check_root()
            stage = Path(tempfile.mkdtemp(prefix=".pending-", dir=self.root))
            info = stage.lstat()
            stage_identity = (info.st_dev, info.st_ino)
            try:
                setup(stage)
                self._check_root()
                assert_no_link_components(stage)
                current = stage.lstat()
                if (current.st_dev, current.st_ino) != stage_identity:
                    raise ValueError("Checkout staging directory changed")
                content = read_repository(stage)
                identity = uuid4().hex
                destination = self.root / identity
                if destination.exists():
                    raise FileExistsError("Checkout identity already exists")
                try:
                    rename_and_sync(stage, destination, exclusive=True)
                except OSError as error:
                    if not stage.exists() and destination.exists():
                        published = destination.lstat()
                        if (published.st_dev, published.st_ino) == stage_identity:
                            raise RepositoryPublishedError(identity, destination) from error
                    raise
                return CreatedCheckout(identity, destination, content)
            finally:
                # Never remove a path that was replaced while setup was running.
                self._check_root()
                if stage.exists() and not stage.is_symlink():
                    current = stage.lstat()
                    if (current.st_dev, current.st_ino) == stage_identity:
                        shutil.rmtree(stage, onexc=_retry_readonly_cleanup)

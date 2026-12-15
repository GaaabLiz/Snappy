"""Connect the Fluent repository manager to background checkout operations."""

from datetime import datetime, timezone
from pathlib import Path

from pylizlib.core.os.git import GitUnavailableError, resolve_git
from PySide6.QtCore import QObject

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.domain.script_definitions import Repository
from snappy.model.script_management.repository_checkout import RepositoryCheckout
from snappy.model.script_management.repository_operations import (
    RepositoryOperations,
    RepositoryPushStatusError,
    RepositoryPushUncertainError,
)
from snappy.view.common.dialogs import confirm
from snappy.view.repository_manager import (
    RepositoryInputDialog,
    RepositoryManagerDialog,
    RepositoryRemovalDialog,
)


class RepositoryManagerController(QObject):
    """Keep the dialog responsive while each request runs in a worker.

    ``submit`` schedules a callable and transfers the result to the GUI thread.
    ``track`` informs the workspace so application close waits for Git work.
    """

    def __init__(self, parent, root: Path, submit, track):
        super().__init__(parent)
        self.root = root
        self.submit = submit
        self.track = track
        self.view = RepositoryManagerDialog(parent)
        self.view.create_requested.connect(lambda: self._add(False))
        self.view.clone_requested.connect(lambda: self._add(True))
        self.view.refresh_requested.connect(self.refresh)
        self.view.operation_requested.connect(self.operation)
        self.view.commit_requested.connect(self.commit)
        self.view.disconnect_requested.connect(self.disconnect)
        self.view.remove_requested.connect(self.preview_removal)

    def open(self):
        """Show the manager and load the initial validated checkout list."""
        self.refresh()
        self.view.exec()
        self.view.deleteLater()

    def _run(self, work, *, display=None):
        if self.view.busy:
            return
        self.view.set_busy(True)
        self.view.show_error("")
        self.track(1)

        finished = False

        def finish():
            nonlocal finished
            if not finished:
                finished = True
                self.track(-1)
                self.view.set_busy(False)

        def completed(result):
            finish()
            (display or self.view.show_checkouts)(result)

        def failed(error):
            finish()
            self._error(error)

        try:
            self.submit(work, completed, on_error=failed, finally_call=finish)
        except Exception:
            finish()
            raise

    def _error(self, error):
        if isinstance(error, RepositoryPushUncertainError):
            self.view.show_error(tr("Push not confirmed. Check the remote before retrying."))
        elif isinstance(error, RepositoryPushStatusError):
            self.view.show_error(
                tr("Push completed, but the repository status could not be refreshed.")
            )
        elif isinstance(error, GitUnavailableError):
            self.view.show_error(tr("Git is unavailable."))
        else:
            self.view.show_error(tr("Repository operation failed: {error}", error=str(error)))

    def refresh(self):
        """List checkouts even if Git is unavailable on this computer."""
        self._run(lambda: RepositoryCheckout(self.root, Path("git")).list_checkouts())

    def _add(self, clone):
        dialog = RepositoryInputDialog(self.view, clone=clone)
        if not dialog.exec():
            return
        name = dialog.name.text().strip()
        description = dialog.description.text().strip()
        remote = dialog.remote.text().strip()
        configured_git = app_settings.get(AppSettings.script_git_path)
        now = datetime.now(timezone.utc)

        def work():
            service = RepositoryCheckout(self.root, resolve_git(configured_git))
            if clone:
                service.clone(remote)
            else:
                service.create(Repository(name, now, now, description), remote)
            return service.list_checkouts()

        self._run(work)

    def operation(self, action, identity):
        if action not in {"status", "fetch", "pull", "push"}:
            raise ValueError("Unsupported repository operation")
        configured_git = app_settings.get(AppSettings.script_git_path)

        def work():
            git = resolve_git(configured_git)
            service = RepositoryOperations(self.root, identity, git)
            result = getattr(service, action)()
            try:
                status = service.status() if action == "push" else result
                snapshot = RepositoryCheckout(self.root, git).list_checkouts()
            except Exception:
                if action == "push":
                    raise RepositoryPushStatusError(
                        "Push completed; status refresh failed"
                    ) from None
                raise
            return snapshot, status

        def display(result):
            snapshot, status = result
            self.view.show_checkouts(snapshot)
            self.view.show_status(identity, status)

        self._run(work, display=display)

    def commit(self, identity, paths, message):
        configured_git = app_settings.get(AppSettings.script_git_path)

        def work():
            git = resolve_git(configured_git)
            service = RepositoryOperations(self.root, identity, git)
            service.commit(tuple(paths), message)
            status = service.status()
            return RepositoryCheckout(self.root, git).list_checkouts(), status

        def display(result):
            snapshot, status = result
            self.view.show_checkouts(snapshot)
            self.view.show_status(identity, status)

        self._run(work, display=display)

    def disconnect(self, identity):
        if not confirm(
            self.view,
            tr("Disconnect repository"),
            tr("Disconnect this repository? Its local files will be kept."),
        ):
            return

        def work():
            service = RepositoryCheckout(self.root, Path("git"))
            service.disconnect(identity)
            return service.list_checkouts()

        self._run(work)

    def preview_removal(self, identity):
        configured_git = app_settings.get(AppSettings.script_git_path)

        def work():
            return RepositoryOperations(
                self.root, identity, resolve_git(configured_git)
            ).preview_removal()

        self._run(work, display=self._confirm_removal)

    def _confirm_removal(self, preview):
        dialog = RepositoryRemovalDialog(self.view, preview)
        if not dialog.exec():
            return
        configured_git = app_settings.get(AppSettings.script_git_path)

        def work():
            git = resolve_git(configured_git)
            RepositoryOperations(self.root, preview.identity, git).remove_checkout(preview)
            return RepositoryCheckout(self.root, git).list_checkouts()

        self._run(work)

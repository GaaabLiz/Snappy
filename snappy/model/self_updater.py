"""Coordinate silent release checks and deferred per-user installation."""

from __future__ import annotations

import os
import platform
import sys
import time
from pathlib import Path

from loguru import logger
from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication

from snappy.application.app import (
    CHECK_INTERVAL_SECONDS,
    GITHUB_OWNER,
    GITHUB_REPOSITORY,
    LAST_CHECK_FILE,
    UPDATE_DIRECTORY,
    AppSettings,
    app,
    app_settings,
)
from snappy.application.i18n import tr
from snappy.core.updates import GitHubReleaseUpdater, ReleaseUpdate, launch_update


class _UpdateWorker(QThread):
    completed = Signal(object, object, bool)
    failed = Signal(str, bool)

    def __init__(self, updater: GitHubReleaseUpdater, *, manual: bool):
        super().__init__()
        self.updater = updater
        self.manual = manual
        self.update: ReleaseUpdate | None = None
        self.downloaded_file: Path | None = None

    def run(self) -> None:
        try:
            self.update = self.updater.check()
            if self.update is not None:
                self.downloaded_file = self.updater.download(self.update)
            self.completed.emit(self.update, self.downloaded_file, self.manual)
        except Exception as error:
            self.failed.emit(str(error), self.manual)


class AutoUpdateController(QObject):
    """Check GitHub in the background and install a downloaded update on exit."""

    notification = Signal(str, str, bool)
    status_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self._worker: _UpdateWorker | None = None
        self._pending_update: tuple[ReleaseUpdate, Path] | None = None
        self._daily_timer = QTimer(self)
        self._daily_timer.setInterval(CHECK_INTERVAL_SECONDS * 1000)
        self._daily_timer.timeout.connect(self._check_if_due)
        AppSettings.auto_check_updates.valueChanged.connect(self._on_auto_check_updates_changed)
        application = QApplication.instance()
        if application is not None:
            application.aboutToQuit.connect(self._install_pending_update)

    @staticmethod
    def _platform_asset_name() -> str | None:
        machine = platform.machine().lower()
        if sys.platform == "win32":
            return "snappy-setup.exe" if machine in {"amd64", "x86_64", "x64"} else None
        if sys.platform == "darwin":
            architecture = {"aarch64": "arm64", "arm64": "arm64", "x86_64": "x86_64"}.get(machine)
            return f"snappy-macos-{architecture}.app.zip" if architecture else None
        if sys.platform.startswith("linux"):
            return "snappy-linux-x86_64.AppImage" if machine in {"x86_64", "amd64"} else None
        return None

    @staticmethod
    def _frozen_build() -> bool:
        return bool(getattr(sys, "frozen", False))

    def start(self) -> None:
        """Schedule a daily release check without delaying the first window."""
        if not self._frozen_build():
            return
        if app_settings.get(AppSettings.auto_check_updates):
            self._on_auto_check_updates_changed(True)

    def _on_auto_check_updates_changed(self, enabled: bool) -> None:
        if not self._frozen_build():
            return
        if not enabled:
            self._daily_timer.stop()
            return
        QTimer.singleShot(8000, self._check_if_due)
        self._daily_timer.start()

    def check_now(self) -> None:
        """Start a manual check from the Information settings tab."""
        if not self._frozen_build():
            self.notification.emit(
                tr("Automatic updates"),
                tr("Updates are available in the installed Snappy application."),
                False,
            )
            return
        self._start_check(manual=True)

    def _check_if_due(self) -> None:
        if not app_settings.get(AppSettings.auto_check_updates):
            return
        try:
            last_check = float(LAST_CHECK_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            last_check = 0
        if time.time() - last_check >= CHECK_INTERVAL_SECONDS:
            self._start_check(manual=False)

    def _start_check(self, *, manual: bool) -> None:
        if self._worker is not None and self._worker.isRunning():
            if manual:
                self.notification.emit(
                    tr("Automatic updates"), tr("An update check is already running."), False
                )
            return
        asset_name = self._platform_asset_name()
        if asset_name is None:
            self.notification.emit(
                tr("Automatic updates"),
                tr("Updates are not available for this operating system or architecture."),
                True,
            )
            return

        try:
            UPDATE_DIRECTORY.mkdir(parents=True, exist_ok=True)
            LAST_CHECK_FILE.write_text(str(time.time()), encoding="utf-8")
        except OSError as error:
            self.notification.emit(tr("Update check failed"), str(error), True)
            return
        version = app.version
        if not version:
            self.notification.emit(
                tr("Update check failed"),
                tr("The current application version is unavailable."),
                True,
            )
            return
        self.status_changed.emit(tr("Checking for updates…"))
        updater = GitHubReleaseUpdater(
            GITHUB_OWNER,
            GITHUB_REPOSITORY,
            version,
            asset_name,
            UPDATE_DIRECTORY,
            user_agent=f"{app.name}/{version}",
        )
        self._worker = _UpdateWorker(updater, manual=manual)
        self._worker.completed.connect(self._check_completed)
        self._worker.failed.connect(self._check_failed)
        self._worker.start()

    def _check_completed(
        self, update: ReleaseUpdate | None, path: Path | None, manual: bool
    ) -> None:
        if update is None or path is None:
            self.status_changed.emit(tr("Snappy is up to date."))
            if manual:
                self.notification.emit(
                    tr("Automatic updates"), tr("You are using the latest Snappy version."), False
                )
            return
        if not self._install_location_is_writable():
            self.status_changed.emit(
                tr("The update was downloaded, but its install folder is not writable.")
            )
            self.notification.emit(
                tr("Update downloaded"),
                tr(
                    "The update is ready, but Snappy is installed in a protected folder. "
                    "Move it to a folder writable by your user to enable automatic updates."
                ),
                True,
            )
            return
        self._pending_update = (update, path)
        self.status_changed.emit(
            tr("Version {version} will install when Snappy closes.", version=update.version)
        )
        self.notification.emit(
            tr("Update ready"),
            tr(
                "Snappy {version} has been downloaded. It will install automatically when "
                "you close Snappy.",
                version=update.version,
            ),
            False,
        )

    def _check_failed(self, message: str, manual: bool) -> None:
        logger.warning("Automatic update check failed: {}", message)
        # Retry after six hours rather than waiting a full day after a network failure.
        try:
            LAST_CHECK_FILE.write_text(
                str(time.time() - CHECK_INTERVAL_SECONDS + 6 * 60 * 60), encoding="utf-8"
            )
        except OSError as error:
            logger.warning("Could not schedule the next update retry: {}", error)
        self.status_changed.emit(tr("Could not check for updates."))
        if manual:
            self.notification.emit(tr("Update check failed"), message, True)

    @staticmethod
    def _install_target() -> Path | None:
        if sys.platform == "darwin":
            executable = Path(sys.executable)
            return next((parent for parent in executable.parents if parent.suffix == ".app"), None)
        if sys.platform.startswith("linux"):
            appimage = os.environ.get("APPIMAGE")
            return Path(appimage) if appimage else Path(sys.executable)
        if sys.platform == "win32":
            return Path(sys.executable)
        return None

    @classmethod
    def _install_location_is_writable(cls) -> bool:
        target = cls._install_target()
        if target is None:
            return False
        return os.access(target.parent, os.W_OK) or sys.platform == "darwin"

    def _install_pending_update(self) -> None:
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.wait()
        if self._pending_update is None and worker is not None:
            if worker.update is not None and worker.downloaded_file is not None:
                self._pending_update = (worker.update, worker.downloaded_file)
        if self._pending_update is None:
            return
        update, downloaded_file = self._pending_update
        target = self._install_target()
        if target is None or not downloaded_file.is_file():
            logger.error("The downloaded Snappy update cannot be installed on this platform.")
            return
        try:
            launch_update(
                downloaded_file,
                target,
                UPDATE_DIRECTORY,
                wait_for_pid=os.getpid(),
                sha256=update.sha256,
            )
            logger.info("Started automatic installation of Snappy {}.", update.version)
        except OSError as error:
            logger.exception("Could not launch the Snappy update helper: {}", error)

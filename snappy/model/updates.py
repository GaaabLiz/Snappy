"""Run release checks and verified downloads outside the GUI thread."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Signal

from snappy.core.updates import GitHubReleaseUpdater, ReleaseUpdate


class UpdateWorker(QThread):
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

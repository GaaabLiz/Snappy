"""Hand a single audited MCP installation request to the Qt installation workflow."""

from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

from PySide6.QtCore import QObject, Qt, Signal, Slot

from snappy.core.snap import SnapshotInstallMetadataError


class InstallCompletion(Protocol):
    def __call__(self, error: Exception | None = None, *, cancelled: bool = False) -> None: ...


InstallHandler = Callable[[str, InstallCompletion, Callable[[], bool]], None]


@dataclass(frozen=True)
class _Request:
    snapshot_id: str
    is_current: Callable[[], bool]
    result: Future[dict]


class McpInstallation(QObject):
    """Allow one waiting client while keeping all dashboard work on the GUI thread."""

    _requested = Signal(object)

    def __init__(self, install: InstallHandler, parent: QObject):
        super().__init__(parent)
        self._install = install
        self._lock = Lock()
        self._pending: Future[dict] | None = None
        self._closed = False
        self._requested.connect(self._start, Qt.ConnectionType.QueuedConnection)

    def submit(self, snapshot_id: str, is_current: Callable[[], bool]) -> dict:
        """Submit from the MCP worker and wait for the real outcome, including confirmation."""
        future: Future[dict] = Future()
        with self._lock:
            if self._closed:
                raise ValueError("Snappy is closing.")
            if self._pending is not None:
                raise ValueError("Another MCP installation is already in progress.")
            self._pending = future
        try:
            self._requested.emit(_Request(snapshot_id, is_current, future))
            return future.result()
        finally:
            with self._lock:
                self._pending = None

    @Slot(object)
    def _start(self, request: _Request) -> None:
        def is_active() -> bool:
            return not request.result.done() and request.is_current()

        def complete(error: Exception | None = None, *, cancelled: bool = False) -> None:
            with self._lock:
                if request.result.done():
                    return
                result: dict = {"snapshot_id": request.snapshot_id, "status": "installed"}
                if isinstance(error, SnapshotInstallMetadataError):
                    result.update(
                        status="installed_with_warning",
                        partial=True,
                        metadata_field=error.metadata_field,
                        metadata_published=error.metadata_published,
                        durability_confirmed=error.durability_confirmed,
                    )
                elif error is not None:
                    request.result.set_exception(error)
                    return
                elif cancelled:
                    if not request.is_current():
                        request.result.set_exception(
                            ValueError("The active catalogue changed during the request.")
                        )
                        return
                    result["status"] = "cancelled"
                request.result.set_result(result)

        if request.result.done():
            return
        if not request.is_current():
            complete(ValueError("The active catalogue changed during the request."))
            return
        try:
            self._install(request.snapshot_id, complete, is_active)
        except Exception as error:
            complete(error)

    @Slot()
    def close(self) -> None:
        """Release the worker when the application event loop is stopping."""
        with self._lock:
            self._closed = True
            if self._pending is not None and not self._pending.done():
                self._pending.set_exception(
                    ValueError("Snappy closed before reporting the installation outcome.")
                )

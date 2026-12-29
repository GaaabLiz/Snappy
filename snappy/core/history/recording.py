"""Context-local deferral of application history writes."""

from contextlib import contextmanager
from contextvars import ContextVar

from .domain import ActionCategory, ActionType
from .store import ActionHistoryStore


class ActionRecorder:
    """Record actions for one profile, optionally outside a catalogue lock."""

    def __init__(self, store: ActionHistoryStore):
        self.store = store
        self._pending: ContextVar[list[tuple[str, str, str]] | None] = ContextVar(
            "deferred_action_history", default=None
        )

    @contextmanager
    def defer(self):
        """Flush nested writes in order when the outer scope exits, even on failure."""
        if self._pending.get() is not None:
            yield
            return
        pending: list[tuple[str, str, str]] = []
        token = self._pending.set(pending)
        try:
            yield
        finally:
            self._pending.reset(token)
            for record in pending:
                self.store.append(*record)

    def log_action(
        self, screen_key: ActionCategory | str, action_key: ActionType | str, details: str = ""
    ) -> None:
        pending = self._pending.get()
        if pending is None:
            self.store.append(screen_key, action_key, details)
        else:
            pending.append((screen_key, action_key, details))

"""Core recovery maintenance fails closed when publication state is unknown."""

from types import SimpleNamespace

from pylizlib.core.os.filesystem.locking import FileLockBusyError

from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.scripts.recovery import maintenance


def test_busy_tree_publication_lock_blocks_directory_cleanup(tmp_path, monkeypatch):
    calls = []
    run_path = tmp_path / "execution" / "old-run"
    history = ExecutionHistory(tmp_path / "history.sqlite")
    monkeypatch.setattr(history, "recover_interrupted", lambda: ())

    def prune_dismissed_finished(*, recovery_safe, **kwargs):
        calls.append(("prune", recovery_safe("old-run", run_path)))

    monkeypatch.setattr(history, "prune_dismissed_finished", prune_dismissed_finished)

    class Publications:
        def __init__(self, _history):
            pass

        def has_unresolved(self, run_id):
            return False

    def pending_tree_publications(_locks):
        raise FileLockBusyError("tree publication lock is busy")

    def clean_expired_directories(history, root, *, recovery_safe, **kwargs):
        calls.append(("clean", recovery_safe("old-run", run_path)))
        return SimpleNamespace(removed=(), skipped=(("old-run", "recovery_required"),))

    logs = SimpleNamespace(removed=())
    monkeypatch.setattr(maintenance, "recover_tree_publications", lambda _locks: ())
    monkeypatch.setattr(maintenance, "pending_tree_publications", pending_tree_publications)
    monkeypatch.setattr(maintenance, "recover_deferred_publications", lambda _history: ())
    monkeypatch.setattr(maintenance, "ExecutionPublications", Publications)
    monkeypatch.setattr(maintenance, "clean_expired_directories", clean_expired_directories)
    monkeypatch.setattr(maintenance, "expire_execution_logs", lambda *args, **kwargs: logs)

    unresolved, report, expired_logs = maintenance.run_maintenance(
        history, tmp_path / "execution", recovery_safe=lambda *_: True
    )

    assert unresolved == ()
    assert report.skipped == (("old-run", "recovery_required"),)
    assert expired_logs is logs
    assert calls == [("clean", False), ("prune", False)]

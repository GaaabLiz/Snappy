"""Durable file-publication intents that do not write history under a catalogue lock."""

import json
from hashlib import sha256
from pathlib import Path

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.model.script_management.execution_publication import ExecutionPublications


class DeferredPublication:
    """Record one action in a private file, then transfer it to history after access.

    A crash before transfer leaves the intent available to maintenance. This
    file is a recovery record, not the execution history database; it must be
    durable before PylizLib exchanges the user's file.
    """

    def __init__(self, history, run_id: str, node_id: str):
        history._lock_path(run_id)
        self.history = history
        self.run_id = run_id
        self.node_id = node_id
        root = history.path.parent / "publication_intents"
        assert_no_link_components(root)
        root.mkdir(mode=0o700, exist_ok=True)
        directory = root / run_id
        assert_no_link_components(directory)
        directory.mkdir(mode=0o700, exist_ok=True)
        self.path = directory / (sha256(node_id.encode("utf-8")).hexdigest() + ".json")
        assert_no_link_components(self.path)
        if self.path.exists():
            raise ValueError("An unresolved publication already exists for this action")

    def begin(self, run_id, node_id, intent):
        """Persist the identities before the filesystem exchange."""
        if (run_id, node_id) != (self.run_id, self.node_id):
            raise ValueError("Publication belongs to another action")
        data = {
            "path": str(intent.path),
            "recovery": str(intent.recovery_path),
            "staged_path": str(intent.staged_path),
            "original": [intent.original.st_dev, intent.original.st_ino],
            "staged": [intent.staged.st_dev, intent.staged.st_ino],
            "parent": [intent.parent.st_dev, intent.parent.st_ino],
        }
        self._write({"run_id": run_id, "node_id": node_id, "intent": data, "state": "pending"})

    def finish(self, run_id, node_id, state):
        """Record a known publication result without touching SQLite."""
        if (run_id, node_id) != (self.run_id, self.node_id):
            raise ValueError("Publication belongs to another action")
        if state not in ("published", "not_published", "uncertain"):
            raise ValueError("Invalid publication state")
        record = json.loads(AtomicFile.read_bytes(self.path))
        record["state"] = state
        self._write(record)

    def _write(self, record):
        assert_no_link_components(self.path)
        AtomicFile.write_bytes(self.path, json.dumps(record, ensure_ascii=False).encode("utf-8"))

    def flush(self):
        """Transfer the durable record to history after releasing catalogue access."""
        if self.path.exists():
            import_deferred_publication(self.history, self.path)


def import_deferred_publication(history, path: Path) -> None:
    """Import an owned record idempotently; keep it on any uncertainty."""
    assert_no_link_components(path)
    record = json.loads(AtomicFile.read_bytes(path))
    run_id, node_id, data, state = (record[key] for key in ("run_id", "node_id", "intent", "state"))
    expected_name = sha256(node_id.encode("utf-8")).hexdigest() + ".json"
    if (
        path.name != expected_name
        or path.parent.name != run_id
        or state not in ("pending", "published", "not_published", "uncertain")
    ):
        raise ValueError("Invalid deferred publication record")
    history._lock_path(run_id)
    encoded = json.dumps(data)
    ExecutionPublications(history)
    with history._connect() as connection:
        if (
            connection.execute("SELECT 1 FROM script_runs WHERE id = ?", (run_id,)).fetchone()
            is None
        ):
            raise ValueError("Deferred publication has no execution")
        existing = connection.execute(
            "SELECT intent, state FROM script_publications WHERE run_id = ? AND node_id = ?",
            (run_id, node_id),
        ).fetchone()
        if existing is None:
            connection.execute(
                "INSERT INTO script_publications VALUES (?, ?, ?, ?)",
                (run_id, node_id, encoded, state),
            )
        elif json.loads(existing[0]) != data or existing[1] != state:
            raise ValueError("Conflicting publication record")
    path.unlink()


def recover_deferred_publications(history) -> tuple[str, ...]:
    """Import unlocked execution intents without replaying file actions.

    Unsafe or malformed records are retained and their run IDs are reported.
    Active executions hold their run lock and are left to finish themselves.
    """
    from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError

    root = history.path.parent / "publication_intents"
    assert_no_link_components(root)
    if not root.exists():
        return ()
    problems = []
    for directory in root.iterdir():
        try:
            assert_no_link_components(directory)
            if not directory.is_dir():
                raise ValueError("Invalid intent directory")
            lock = FileLock(history._lock_path(directory.name), create_mode=None)
            with lock:
                for path in directory.glob("*.json"):
                    import_deferred_publication(history, path)
        except FileLockBusyError:
            continue
        except (OSError, ValueError, KeyError, TypeError):
            problems.append(directory.name)
    return tuple(problems)

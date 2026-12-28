"""Validate the current transaction journal formats."""

import json

import pytest

from snappy.core.snap.storage.journal.models import JournalCodec
from snappy.core.snap.storage.transactions import (
    SnapshotTransactionJournal,
    TransactionRecoveryError,
)


def test_codec_preserves_unknown_fields_for_local_operations(tmp_path):
    """Typing does not introduce stricter validation or drop future payload fields."""
    payload = {
        "version": 1,
        "scope_root": tmp_path.as_posix(),
        "operation": "future",
        "state": "prepared",
        "payload": {"unknown": [1, 2]},
        "future": 10,
    }
    assert JournalCodec.validate(payload, tmp_path) is None
    assert json.loads(JournalCodec.encode(payload)) == payload
    assert JournalCodec.encode(payload) == json.dumps(payload, indent=2)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"version": 3, "state": "unknown"}, "Unsupported snapshot transaction journal version"),
        ({"scope_root": "other", "operation": 1}, "belongs to another storage scope"),
        ({"operation": 1}, "operation must be a string"),
        ({"state": "unknown"}, "invalid state"),
        ({"payload": []}, "payload must be an object"),
    ],
)
def test_codec_retains_validation_order(tmp_path, changes, message):
    """Malformed fields keep their prior error category and first reported failure."""
    payload = {
        "version": 1,
        "scope_root": tmp_path.as_posix(),
        "operation": "local",
        "state": "prepared",
        "payload": {},
    }
    payload.update(changes)
    with pytest.raises(TransactionRecoveryError, match=message):
        JournalCodec.validate(payload, tmp_path)


@pytest.mark.parametrize("version", [True, 1, 2, 3, 4])
def test_edit_rejects_obsolete_versions(tmp_path, version):
    journal = SnapshotTransactionJournal.begin(tmp_path, "edit")
    with pytest.raises(TransactionRecoveryError, match="Unsupported"):
        JournalCodec.validate(dict(journal.payload, version=version), tmp_path)


def test_new_edits_keep_rollback_progress_with_a_portable_scope(tmp_path):
    """New edits retain their decision across different catalogue mounts."""
    journal = SnapshotTransactionJournal.begin(tmp_path, "edit")
    assert journal.payload["version"] == 5
    assert journal.payload["scope_root"] == tmp_path.name
    assert journal.payload["payload"]["rollback_phase"] == "not_started"
    JournalCodec.validate(journal.payload, tmp_path)


def test_sync_paths_remain_portable(tmp_path):
    scope = tmp_path / "snapshot"
    scope.mkdir()
    payload = {
        "version": 5,
        "scope_root": scope.name,
        "operation": "sync",
        "state": "prepared",
        "payload": {
            "entries": [
                {
                    "stage": str(scope / "stage"),
                    "destination": str(scope / "destination"),
                    "backup": str(scope / "backup"),
                }
            ],
            "staging_roots": [str(scope / "staging_root")],
        },
    }

    encoded = JournalCodec.encode(payload, scope)
    decoded = JournalCodec.decode(json.loads(encoded), scope)

    assert decoded["payload"]["entries"][0]["stage"] == str(scope / "stage")
    assert json.loads(encoded)["payload"]["entries"][0]["stage"] == "stage"

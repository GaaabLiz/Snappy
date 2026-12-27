"""Unresolved tree journals should only block the paths they can restore."""

import json
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from pylizlib.core.os.filesystem.atomic import AtomicFile

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_local_copy import run_local_replacement
from snappy.model.script_management.execution_tree_publication import (
    _tree_content_fingerprint,
    pending_tree_publications,
    recover_tree_publications,
)
from snappy.model.script_management.execution_zip import run_zip_extraction


def _interrupted_copy(destination, locks):
    target = destination / "one"
    target.write_text("original")
    original = target.lstat()
    stage = destination / ".snappy-copy-interrupted"
    stage.mkdir()
    replacement = stage / "replacement"
    replacement.write_text("staged")
    recovery = stage / "previous"
    target.rename(recovery)
    target.write_text("created after interruption")
    staged = replacement.lstat()
    record = {
        "stage": str(stage),
        "stage_identity": [stage.lstat().st_dev, stage.lstat().st_ino],
        "parent": [destination.lstat().st_dev, destination.lstat().st_ino],
        "kind": "copy",
        "done": False,
        "entries": [["one", [original.st_dev, original.st_ino], [staged.st_dev, staged.st_ino]]],
        "published_content": {"one": _tree_content_fingerprint(replacement, lambda: None)},
    }
    journal = locks / "tree-publication-interrupted.json"
    AtomicFile.write_bytes(journal, json.dumps(record).encode())
    return journal, stage, target, recovery, replacement


def test_unreadable_publication_journal_is_visible_and_blocks_unscoped_work(tmp_path):
    destination = tmp_path / "destination"
    destination.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    journal = locks / "tree-publication-broken.json"
    journal.write_bytes(b"not-json")

    [publication] = pending_tree_publications(locks)

    assert publication.journal == journal
    assert publication.stage is None
    assert publication.status == "damaged"
    assert publication.problem
    assert publication.block_all is True

    source = tmp_path / "source"
    source.mkdir()
    (source / "two").write_text("replacement")
    task = SimpleNamespace(is_cancelled=False)
    with pytest.raises(OSError, match="cannot be scoped safely"):
        run_local_replacement(
            d.ReplaceLocalEntry(
                "node",
                "Copy",
                source_directory=str(source),
                relative_path="two",
                destination=str(destination / "two"),
            ),
            task,
            protected=(),
            locks=locks,
        )
    assert not (destination / "two").exists()
    assert journal.exists()


@pytest.mark.parametrize("operation", ["copy", "zip"])
def test_unresolved_journal_allows_an_unrelated_tree_publication(tmp_path, operation):
    destination = tmp_path / "destination"
    destination.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    journal, _, target, recovery, _ = _interrupted_copy(destination, locks)
    assert recover_tree_publications(locks) == (str(journal),)

    task = SimpleNamespace(is_cancelled=False)
    if operation == "copy":
        source = tmp_path / "source"
        source.mkdir()
        (source / "two").write_text("replacement")
        result = run_local_replacement(
            d.ReplaceLocalEntry(
                "node",
                "Copy",
                source_directory=str(source),
                relative_path="two",
                destination=str(destination / "two"),
            ),
            task,
            protected=(),
            locks=locks,
        )
        assert result.path == destination / "two"
    else:
        archive = tmp_path / "two.zip"
        with ZipFile(archive, "w") as output:
            output.writestr("two", "replacement")
        run_zip_extraction(
            d.ExtractZip(
                "node",
                "Extract",
                archive=str(archive),
                destination=d.ZipDestination.CUSTOM,
                custom_directory=str(destination),
                replace_contents=True,
            ),
            tmp_path,
            task,
            protected=(),
            locks=locks,
        )

    assert (destination / "two").read_text() == "replacement"
    assert target.read_text() == "created after interruption"
    assert recovery.read_text() == "original"
    assert journal.exists()


@pytest.mark.parametrize("operation", ["copy", "zip"])
def test_missing_recovery_workspace_only_blocks_its_destination(tmp_path, operation):
    destination = tmp_path / "destination"
    destination.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    journal, stage, target, recovery, replacement = _interrupted_copy(destination, locks)
    moved_stage = destination / ".snappy-copy-moved"
    stage.rename(moved_stage)

    assert recover_tree_publications(locks) == (str(journal),)
    [publication] = pending_tree_publications(locks)
    assert publication.status == "damaged"
    assert publication.block_all is False
    assert publication.entries[0].destination == target
    assert "workspace changed" in publication.problem.lower()

    task = SimpleNamespace(is_cancelled=False)
    if operation == "copy":
        source = tmp_path / "source"
        source.mkdir()
        (source / "two").write_text("replacement")
        result = run_local_replacement(
            d.ReplaceLocalEntry(
                "node",
                "Copy",
                source_directory=str(source),
                relative_path="two",
                destination=str(destination / "two"),
            ),
            task,
            protected=(),
            locks=locks,
        )
        assert result.path == destination / "two"
    else:
        archive = tmp_path / "two.zip"
        with ZipFile(archive, "w") as output:
            output.writestr("two", "replacement")
        run_zip_extraction(
            d.ExtractZip(
                "node",
                "Extract",
                archive=str(archive),
                destination=d.ZipDestination.CUSTOM,
                custom_directory=str(destination),
                replace_contents=True,
            ),
            tmp_path,
            task,
            protected=(),
            locks=locks,
        )

    assert (destination / "two").read_text() == "replacement"
    assert target.read_text() == "created after interruption"
    assert (moved_stage / "previous").read_text() == "original"
    assert journal.exists()
    assert not stage.exists()
    assert not recovery.exists()
    assert not replacement.exists()


def test_pending_tree_publications_classify_valid_workspace(tmp_path):
    destination = tmp_path / "destination"
    destination.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    journal, stage, target, recovery, replacement = _interrupted_copy(destination, locks)
    target.unlink()
    replacement.rename(target)

    [publication] = pending_tree_publications(locks)

    assert publication.journal == journal
    assert publication.stage == stage
    assert publication.status == "valid"
    assert publication.problem is None
    assert publication.block_all is False
    assert publication.entries[0].destination == target
    assert recovery.read_text() == "original"


@pytest.mark.parametrize(
    ("field", "value", "remove", "block_all"),
    [
        ("stage_identity", None, True, False),
        ("parent", ["invalid", 2], False, True),
        ("version", 2, False, False),
        ("published_content", {"one": "invalid"}, False, False),
    ],
)
def test_incomplete_publication_journals_are_visible_as_damaged(
    tmp_path, field, value, remove, block_all
):
    destination = tmp_path / "destination"
    destination.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    journal, stage, target, _, _ = _interrupted_copy(destination, locks)
    record = json.loads(journal.read_text())
    if remove:
        record.pop(field)
    else:
        record[field] = value
    AtomicFile.write_bytes(journal, json.dumps(record).encode())

    assert recover_tree_publications(locks) == (str(journal),)
    [publication] = pending_tree_publications(locks)

    assert publication.journal == journal
    assert publication.status == "damaged"
    assert publication.problem
    assert publication.block_all is block_all
    if not block_all:
        assert publication.stage == stage
        assert publication.entries[0].destination == target


@pytest.mark.parametrize("operation", ["copy", "zip"])
def test_unresolved_journal_blocks_an_overlapping_tree_publication(tmp_path, operation):
    destination = tmp_path / "destination"
    destination.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    journal, _, target, recovery, _ = _interrupted_copy(destination, locks)
    assert recover_tree_publications(locks) == (str(journal),)
    task = SimpleNamespace(is_cancelled=False)

    if operation == "copy":
        source = tmp_path / "source"
        source.mkdir()
        (source / "one").write_text("replacement")

        def publish():
            return run_local_replacement(
                d.ReplaceLocalEntry(
                    "node",
                    "Copy",
                    source_directory=str(source),
                    relative_path="one",
                    destination=str(target),
                ),
                task,
                protected=(),
                locks=locks,
            )
    else:
        archive = tmp_path / "one.zip"
        with ZipFile(archive, "w") as output:
            output.writestr("one", "replacement")

        def publish():
            return run_zip_extraction(
                d.ExtractZip(
                    "node",
                    "Extract",
                    archive=str(archive),
                    destination=d.ZipDestination.CUSTOM,
                    custom_directory=str(destination),
                    replace_contents=True,
                ),
                tmp_path,
                task,
                protected=(),
                locks=locks,
            )

    with pytest.raises(OSError, match="requires recovery"):
        publish()
    assert target.read_text() == "created after interruption"
    assert recovery.read_text() == "original"
    assert journal.exists()


def test_pending_tree_publications_expose_destination_and_recovery_paths(tmp_path):
    destination = tmp_path / "destination"
    destination.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    journal, stage, target, recovery, replacement = _interrupted_copy(destination, locks)

    [record] = pending_tree_publications(locks)

    assert record.journal == journal
    assert record.stage == stage
    [entry] = record.entries
    assert entry.destination == target
    assert entry.recovery_path == recovery
    assert entry.replacement_path == replacement
    assert record.status == "conflict"
    assert record.problem
    assert record.block_all is False


def test_pending_tree_publication_classifies_edited_published_content_as_conflict(tmp_path):
    destination = tmp_path / "destination"
    destination.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    journal, _, target, _, replacement = _interrupted_copy(destination, locks)
    target.unlink()
    replacement.rename(target)
    target.write_text("edited after publication", encoding="utf-8")

    [publication] = pending_tree_publications(locks)

    assert publication.journal == journal
    assert publication.status == "conflict"
    assert publication.problem is not None
    assert "published content changed" in publication.problem.lower()

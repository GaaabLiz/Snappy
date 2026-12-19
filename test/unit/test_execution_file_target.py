from contextlib import contextmanager

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_file_target import resolve_file_target


def test_local_and_working_directory_targets(tmp_path):
    target = tmp_path / "file.txt"
    target.write_text("data")
    for location, path in (
        (d.FileLocation.LOCAL, str(target)),
        (d.FileLocation.WORKING_DIRECTORY, "file.txt"),
    ):
        with resolve_file_target(d.FileTarget(location, path), tmp_path) as resolved:
            assert resolved == target


def test_rejects_escape_and_links(tmp_path):
    external = tmp_path / "external.txt"
    external.write_text("data")
    root = tmp_path / "root"
    root.mkdir()
    (root / "linked.txt").symlink_to(external)
    for name in ("../external.txt", "linked.txt", "missing.txt"):
        with pytest.raises((ValueError, OSError)):
            with resolve_file_target(d.FileTarget(d.FileLocation.WORKING_DIRECTORY, name), root):
                pass


def test_snapshot_scope_remains_held_until_edit_finishes(tmp_path):
    (tmp_path / "file.txt").write_text("data")
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "file.txt",
        catalogue_id="cat",
        snapshot_id="snap",
        folder_id="folder",
    )
    events = []

    @contextmanager
    def scope(received):
        assert received == target
        events.append("enter")
        try:
            yield tmp_path
        finally:
            events.append("exit")

    with pytest.raises(ValueError, match="coordinated"):
        with resolve_file_target(target, tmp_path):
            pass
    with resolve_file_target(target, tmp_path, association_scope=scope) as path:
        assert path.read_text() == "data"
        assert events == ["enter"]
    assert events == ["enter", "exit"]

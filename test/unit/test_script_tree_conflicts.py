"""Concurrent destination changes must survive local script publication."""

from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions import archives as execution_zip
from snappy.core.scripts.actions import local_copy as execution_local_copy
from snappy.core.scripts.recovery.tree_versions import retained_tree_versions


@pytest.mark.parametrize("kind", ["copy", "zip"])
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("during_move", [False, True])
def test_concurrent_destination_edit_survives(tmp_path, monkeypatch, kind, nested, during_move):
    root = tmp_path / "destination"
    root.mkdir()
    target = root / "entry"
    relative = Path("nested.txt") if nested else Path(".")
    if nested:
        target.mkdir()
    (target / relative).write_text("original")
    locks = tmp_path / "locks"
    locks.mkdir()
    task = SimpleNamespace(is_cancelled=False)

    if kind == "copy":
        source = tmp_path / "source"
        source.mkdir()
        if nested:
            (source / "entry").mkdir()
        (source / "entry" / relative).write_text("new")
        module = execution_local_copy
        stage_name = "_copy_entry"
        action = d.ReplaceLocalEntry(
            "node",
            "Copy",
            source_directory=str(source),
            relative_path="entry",
            destination=str(target),
        )
        args = (action, task)
        operation = module.run_local_replacement
    else:
        archive_path = tmp_path / "input.zip"
        with ZipFile(archive_path, "w") as archive:
            archive.writestr((Path("entry") / relative).as_posix(), "new")
        module = execution_zip
        stage_name = "extract_zip"
        action = d.ExtractZip("node", "Zip", archive=str(archive_path), replace_contents=True)
        args = (action, root, task)
        operation = module.run_zip_extraction

    if during_move:
        move = module.rename_and_sync

        def edit_after_move(source, destination, **kwargs):
            move(source, destination, **kwargs)
            if source == target:
                (destination / relative).write_text("user edit")

        monkeypatch.setattr(module, "rename_and_sync", edit_after_move)
    else:
        stage = getattr(module, stage_name)

        def edit_while_staging(*args, **kwargs):
            stage(*args, **kwargs)
            (target / relative).write_text("user edit")

        monkeypatch.setattr(module, stage_name, edit_while_staging)

    with pytest.raises(ValueError, match="Destination changed"):
        operation(*args, protected=(), locks=locks)
    assert (target / relative).read_text() == "user edit"
    assert not list(locks.glob("tree-publication-*.json"))
    if during_move:
        [version] = retained_tree_versions(locks)
        assert version.role == "rollback"
        assert version.recovery_path is not None
        retained = version.recovery_path / relative if nested else version.recovery_path
        assert retained.read_text() == "new"
        assert list(root.glob(".snappy-*")) == [version.stage]
    else:
        assert retained_tree_versions(locks) == ()
        assert not list(root.glob(".snappy-*"))

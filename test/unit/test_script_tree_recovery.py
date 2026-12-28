"""Crash recovery for the two local tree actions."""

import os
import subprocess
import sys

import pytest

from snappy.core.scripts.recovery.tree_publication import recover_tree_publications

WORKER = """
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from snappy.core.scripts import domain as d
from snappy.core.scripts.actions import local_copy as execution_local_copy
from snappy.core.scripts.actions import archives as execution_zip

root = Path(sys.argv[1])
kind = sys.argv[2]
stop_at = int(sys.argv[3])
rollback = sys.argv[4] == "True"
module = execution_local_copy if kind == "copy" else execution_zip
real_move = module.rename_and_sync
calls = 0

def interrupt(source, target, **kwargs):
    global calls
    calls += 1
    real_move(source, target, **kwargs)
    if calls == stop_at:
        os._exit(37)
    if rollback and calls == 2:
        raise OSError("force rollback after publication")

module.rename_and_sync = interrupt
if stop_at == 0:
    from snappy.core.scripts.recovery import tree_publication as execution_tree_publication
    execution_tree_publication._finish = lambda *_: os._exit(37)
task = SimpleNamespace(is_cancelled=False)
options = dict(protected=(), locks=root / "locks")
if kind == "copy":
    module.run_local_replacement(
        d.ReplaceLocalEntry("node", "Copy", source_directory=str(root / "source"),
                            relative_path="one", destination=str(root / "destination" / "one")),
        task, **options,
    )
else:
    module.run_zip_extraction(
        d.ExtractZip("node", "Zip", archive=str(root / "input.zip"), replace_contents=True),
        root / "destination", task, **options,
    )
"""


@pytest.mark.parametrize(
    ("kind", "move", "rollback"),
    [
        ("copy", 0, False),
        ("zip", 0, False),
        ("copy", 1, False),
        ("copy", 2, False),
        ("zip", 1, False),
        ("zip", 2, False),
        ("zip", 3, False),
        ("zip", 4, False),
        ("copy", 3, True),
        ("copy", 4, True),
        ("zip", 3, True),
        ("zip", 4, True),
    ],
)
def test_restart_restores_tree_action(tmp_path, kind, move, rollback):
    from zipfile import ZipFile

    source = tmp_path / "source"
    source.mkdir()
    (source / "one").write_text("new one")
    destination = tmp_path / "destination"
    destination.mkdir()
    (destination / "one").write_text("old one")
    (destination / "two").write_text("old two")
    locks = tmp_path / "locks"
    locks.mkdir()
    with ZipFile(tmp_path / "input.zip", "w") as archive:
        archive.writestr("one", "new one")
        archive.writestr("two", "new two")

    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    result = subprocess.run(
        [sys.executable, "-c", WORKER, str(tmp_path), kind, str(move), str(rollback)],
        env=env,
        check=False,
        timeout=15,
    )
    assert result.returncode == 37
    assert recover_tree_publications(locks) == ()
    assert recover_tree_publications(locks) == ()
    visible = [path for path in destination.iterdir() if not path.name.startswith(".snappy-")]
    assert {path.name: path.read_text() for path in visible} == {
        "one": "new one" if move == 0 else "old one",
        "two": "new two" if move == 0 and kind == "zip" else "old two",
    }
    recoveries = list(destination.glob(".snappy-*"))
    assert len(recoveries) == 1
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    versions = retained_tree_versions(locks)
    if move == 0:
        assert all(version.role == "previous" for version in versions)
        previous = recoveries[0] / "previous"
        if kind == "copy":
            assert previous.read_text() == "old one"
        else:
            assert {path.name: path.read_text() for path in previous.iterdir()} == {
                "one": "old one",
                "two": "old two",
            }
    else:
        assert all(version.role == "rollback" for version in versions)
        expected_names = {"one"} if kind == "copy" or rollback or move <= 2 else {"one", "two"}
        assert len(versions) == len(expected_names)
        if kind == "zip":
            assert {version.recovery_path.name for version in versions} == expected_names
        retained = {
            version.recovery_path.name: version.recovery_path.read_text() for version in versions
        }
        assert retained == (
            {"replacement": "new one"}
            if kind == "copy"
            else (
                {"one": "new one"}
                if rollback or move <= 2
                else {"one": "new one", "two": "new two"}
            )
        )
    assert not list(locks.glob("tree-publication-*.json"))

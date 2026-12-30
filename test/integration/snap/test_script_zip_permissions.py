import os
from types import SimpleNamespace

import pytest

from snappy.core.scripts import domain as d
from snappy.core.scripts.history.store import ExecutionHistory


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission modes")
@pytest.mark.parametrize("mask", [0o022, 0o077])
def test_script_zip_private(snapshot_workspace, mask):
    from snappy.core.scripts.actions.archives import run_zip_extraction
    from snappy.core.scripts.actions.local_copy import run_local_backup

    w = snapshot_workspace
    source = w / "source"
    source.mkdir(mode=0o700)
    f = source / "private"
    f.write_text("private")
    f.chmod(0o600)
    archives = w / "archives"
    archives.mkdir()
    target = w / "target"
    target.mkdir()
    h = ExecutionHistory(w / "history.db")
    task = SimpleNamespace(is_cancelled=False)
    backup = d.CreateBackup(
        "backup",
        "Backup",
        source=d.TargetSource.LOCAL_FOLDER,
        local_folder=str(source),
        backup_directory=str(archives),
    )
    zip_path = run_local_backup(backup, task, protected=(), locks=h.locks).archive
    previous_mask = os.umask(mask)
    try:
        run_zip_extraction(
            d.ExtractZip("zip", "Extract", archive=str(zip_path)),
            target,
            task,
            protected=(),
            locks=h.locks,
        )
    finally:
        os.umask(previous_mask)
    assert (
        oct((target / "source").stat().st_mode & 0o777),
        oct((target / "source/private").stat().st_mode & 0o777),
    ) == ("0o700", "0o600")


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission modes")
def test_external_zip_cannot_publish_privileged_or_shared_write_modes(tmp_path):
    import stat
    from zipfile import ZipFile, ZipInfo

    from snappy.core.snap.storage.archives import extract_zip

    archive = tmp_path / "external.zip"
    with ZipFile(archive, "w") as zipped:
        executable = ZipInfo("executable")
        executable.create_system = 3
        executable.external_attr = (stat.S_IFREG | 0o6777) << 16
        zipped.writestr(executable, b"contents")
        unknown = ZipInfo("untyped")
        unknown.create_system = 0
        zipped.writestr(unknown, b"contents")

    target = tmp_path / "target"
    extract_zip(archive, target)
    assert stat.S_IMODE((target / "executable").stat().st_mode) == 0o755
    assert stat.S_IMODE((target / "untyped").stat().st_mode) == 0o600

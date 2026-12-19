"""Import previews are bounded, inert and detect changes after review."""

import pytest

from snappy.model.script_management.exchange_file import (
    MAX_EXCHANGE_BYTES,
    preview_exchange,
    verify_exchange_preview,
)
from snappy.model.script_management.serialization import serialize_resource
from test.unit.test_script_definitions import REPO, SCRIPT, VAR


def test_preview_accepts_single_definition_and_detects_changes(tmp_path):
    path = tmp_path / "share.json"
    path.write_bytes(serialize_resource(SCRIPT))
    preview = preview_exchange(path)
    assert preview.exchange.resource == SCRIPT
    verify_exchange_preview(preview)
    path.write_bytes(serialize_resource(VAR))
    with pytest.raises(ValueError, match="changed after preview"):
        verify_exchange_preview(preview)


def test_preview_rejects_non_shareable_large_and_linked_files(tmp_path):
    path = tmp_path / "share.json"
    path.write_bytes(serialize_resource(REPO))
    with pytest.raises(ValueError, match="shareable"):
        preview_exchange(path)
    path.write_bytes(b"x" * (MAX_EXCHANGE_BYTES + 1))
    with pytest.raises(ValueError, match="size"):
        preview_exchange(path)
    link = tmp_path / "link.json"
    link.symlink_to(path)
    with pytest.raises((ValueError, OSError)):
        preview_exchange(link)


def test_export_requires_confirmation_and_rejects_managed_checkouts(tmp_path):
    from snappy.domain.script_definitions import Exchange
    from snappy.model.script_management.exchange_file import export_exchange, target_revision

    repositories = tmp_path / "repositories"
    repositories.mkdir()
    path = tmp_path / "export.json"
    path.write_text("original")
    with pytest.raises(FileExistsError):
        export_exchange(path, Exchange(VAR), repositories)
    assert path.read_text() == "original"
    revision = target_revision(path)
    path.write_text("changed")
    with pytest.raises(ValueError, match="changed after confirmation"):
        export_exchange(path, Exchange(VAR), repositories, replace=True, expected_revision=revision)
    assert path.read_text() == "changed"
    export_exchange(
        path, Exchange(VAR), repositories, replace=True, expected_revision=target_revision(path)
    )
    assert preview_exchange(path).exchange == Exchange(VAR)
    with pytest.raises(ValueError, match="repository manager"):
        export_exchange(repositories / "export.json", Exchange(VAR), repositories)
    fresh = tmp_path / "new.json"
    export_exchange(fresh, Exchange(SCRIPT), repositories)
    assert preview_exchange(fresh).exchange == Exchange(SCRIPT)


def test_preview_rejects_fifo_without_waiting_for_a_writer(tmp_path):
    import os

    if not hasattr(os, "mkfifo"):
        pytest.skip("Named pipes are unavailable")
    path = tmp_path / "pipe.json"
    os.mkfifo(path)
    with pytest.raises((ValueError, OSError)):
        preview_exchange(path)

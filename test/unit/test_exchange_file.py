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

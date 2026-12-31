from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from snappy.model.manual_artifact import (
    verify_manual_distribution,
    verify_manual_resource_hashes,
)


def test_offline_manual_artifact_hashes_and_search_are_complete():
    result = verify_manual_distribution()

    assert result["hash_files"] == 80
    assert result["articles"] == {"en": 37, "it": 37}
    assert result["search_results"]["en"] > 0
    assert result["search_results"]["it"] > 0


def test_manual_artifact_hash_check_rejects_changed_resource(tmp_path: Path):
    manual_copy = tmp_path / "manuals"
    shutil.copytree(Path("snappy/manuals"), manual_copy)
    article = manual_copy / "en" / "getting-started" / "introduction.md"
    article.write_text(article.read_text(encoding="utf-8") + "\nchanged\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Manual checksum mismatch"):
        verify_manual_resource_hashes(manual_copy)

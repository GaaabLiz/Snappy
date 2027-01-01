from __future__ import annotations

import sys
from pathlib import Path

import pytest

from snappy.model.manual import ManualRepository


def test_manual_modules_are_generated_under_application_resources():
    root = Path(__file__).resolve().parents[2]
    for module in ("manuals_index.py", "manuals_it.py", "manuals_en.py"):
        assert (root / "snappy/application/resources" / module).is_file()
        assert not (root / "snappy" / module).exists()


def test_manual_modules_are_loaded_lazily_per_language():
    sys.modules.pop("snappy.application.resources.manuals_it", None)
    sys.modules.pop("snappy.application.resources.manuals_en", None)
    repository = ManualRepository()
    assert "snappy.application.resources.manuals_it" not in sys.modules
    assert "snappy.application.resources.manuals_en" not in sys.modules

    index = repository.get_index("it")
    assert len(index.articles) >= 30
    assert "snappy.application.resources.manuals_it" not in sys.modules
    article, markdown = repository.get_article("snapshots.install", "it")
    assert article.id == "snapshots.install"
    assert markdown.startswith("# ")
    assert "snappy.application.resources.manuals_it" in sys.modules
    assert "snappy.application.resources.manuals_en" not in sys.modules


def test_manual_link_resolution_and_language_fallback():
    repository = ManualRepository()
    resolved, anchor = repository.resolve_link("scripts.editor", "node-reference.md#input", "en")
    assert (resolved, anchor) == ("scripts.nodes", "input")
    assert repository.resolve_link("scripts.editor", "../../outside.md", "en") is None
    assert repository.resolve_link("scripts.editor", "https://example.com", "en") is None
    article, markdown = repository.get_article("snapshots.install", "it")
    assert article.title == "Installare uno snapshot"
    assert "Installare" in markdown


@pytest.mark.parametrize("language", ("it", "en"))
def test_search_is_accent_insensitive_and_bounded(language):
    repository = ManualRepository()
    query = "piu ampi" if language == "it" else "working directory"
    results = repository.search(query, language, limit=3)
    assert results
    assert len(results) <= 3

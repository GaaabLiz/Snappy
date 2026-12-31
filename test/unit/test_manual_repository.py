import json

import pytest

from snappy.model.manual import ManualRepository, build_manual_search_indexes


def _repository_root(tmp_path, *, italian=True):
    (tmp_path / "it" / "guide").mkdir(parents=True)
    (tmp_path / "en" / "guide").mkdir(parents=True)
    data = {
        "version": 1,
        "sections": [
            {
                "id": "guide",
                "icon": "INFO",
                "title": {"it": "Guida", "en": "Guide"},
                "articles": [
                    {"id": "guide.start", "path": "guide/start.md"},
                    {"id": "guide.next", "path": "guide/next.md"},
                ],
            }
        ],
    }
    (tmp_path / "index.json").write_text(json.dumps(data), encoding="utf-8")
    (tmp_path / "en" / "guide" / "start.md").write_text(
        "# Start safely\n\nRead the café guide.\n\n[Next](next.md#details)\n",
        encoding="utf-8",
    )
    (tmp_path / "en" / "guide" / "next.md").write_text(
        "# Next topic\n\n## Details\n",
        encoding="utf-8",
    )
    if italian:
        (tmp_path / "it" / "guide" / "start.md").write_text(
            "# Inizia in sicurezza\n\nLeggi la guida del caffè.\n\n[Avanti](next.md#dettagli)\n",
            encoding="utf-8",
        )
        (tmp_path / "it" / "guide" / "next.md").write_text(
            "# Argomento successivo\n\n## Dettagli\n",
            encoding="utf-8",
        )
    return ManualRepository(tmp_path)


def test_index_article_and_language_fallback(tmp_path):
    repository = _repository_root(tmp_path, italian=False)

    italian = repository.get_index("it")
    article, markdown = repository.get_article("guide.start", "it")

    assert italian.language == "it"
    assert italian.articles[0].title == "Start safely"
    assert article.title == "Start safely"
    assert "café" in markdown
    assert repository.get_index("fr").language == "en"


def test_links_are_relative_and_cannot_escape_the_manual(tmp_path):
    repository = _repository_root(tmp_path)

    assert repository.resolve_link("guide.start", "next.md#details", "en") == (
        "guide.next",
        "details",
    )
    assert repository.resolve_link("guide.start", "../../../../etc/passwd", "en") is None
    assert repository.resolve_link("guide.start", "https://example.com", "en") is None


def test_index_refreshes_after_a_development_markdown_edit(tmp_path):
    repository = _repository_root(tmp_path)
    path = tmp_path / "en" / "guide" / "start.md"

    assert repository.get_index("en").articles[0].title == "Start safely"
    path.write_text("# Updated title with a different size\n", encoding="utf-8")

    assert repository.get_index("en").articles[0].title == "Updated title with a different size"


def test_installed_repository_uses_generated_title_map(tmp_path):
    repository = _repository_root(tmp_path)
    (tmp_path / "titles.en.json").write_text(
        json.dumps(
            {
                "version": 1,
                "language": "en",
                "titles": {"guide.start": "Prebuilt title", "guide.next": "Next topic"},
            }
        ),
        encoding="utf-8",
    )
    repository._development = False

    assert repository.get_index("en").articles[0].title == "Prebuilt title"


def test_repository_rejects_non_relative_index_paths(tmp_path):
    repository = _repository_root(tmp_path)
    data = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    data["sections"][0]["articles"][0]["path"] = "../outside.md"
    (tmp_path / "index.json").write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="not relative"):
        repository.get_index("en")


def test_packaged_corpus_searches_accent_insensitively_and_by_multiple_terms():
    repository = ManualRepository()

    results = repository.search("attivita cronologia", "it")

    assert results
    assert results[0].article.id == "history.actions"
    assert results[0].matches
    assert any("attività" in match.casefold() for match in results[0].matches)
    assert len(repository.search("attività cronologia", "it")) == len(results)


def test_search_uses_index_candidates_and_refreshes_after_source_edit(tmp_path):
    repository = _repository_root(tmp_path)
    assert [result.article.id for result in repository.search("cafe guide", "en")] == [
        "guide.start"
    ]

    source_reads = []
    original_get_article = repository.get_article

    def tracking_get_article(topic_id, language):
        source_reads.append(topic_id)
        return original_get_article(topic_id, language)

    repository.get_article = tracking_get_article
    repository.search("cafe guide", "en")
    assert source_reads == ["guide.start"]

    (tmp_path / "en" / "guide" / "next.md").write_text(
        "# Next topic\n\nA unique lantern signal.\n", encoding="utf-8"
    )
    refreshed = repository.search("unique lantern", "en")
    assert [result.article.id for result in refreshed] == ["guide.next"]


def test_built_search_database_is_usable_as_packaged_data(tmp_path):
    repository = _repository_root(tmp_path)
    outputs = build_manual_search_indexes(tmp_path)

    assert {path.name for path in outputs} == {"search.it.sqlite", "search.en.sqlite"}
    repository._development = False
    assert [result.article.id for result in repository.search("cafe guide", "en")] == [
        "guide.start"
    ]

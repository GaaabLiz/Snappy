from snappy.model.manual import ManualRepository
from snappy.view.help import HelpView


def test_help_view_renders_one_article_and_formatted_admonitions(qtbot):
    view = HelpView()
    qtbot.addWidget(view)
    view.ensure_reader()
    index = ManualRepository().get_index("en")
    view.set_index(index)
    article, markdown = ManualRepository().get_article("snapshots.install", "en")

    view.show_article(article, markdown)

    rendered = view.reader.toPlainText()
    assert rendered.startswith("Install a snapshot")
    assert "Warning" in rendered
    assert "Confirm every associated destination" in rendered
    assert view.breadcrumb.text() == "Snapshots  /  Install a snapshot"
    assert view.reader.document().toHtml().count("<h1") == 1

import ast
import re
from pathlib import Path

from snappy.application import i18n


def test_tr_and_language_switching():
    i18n.set_language("en")
    assert i18n.get_language() == "en"
    assert i18n.tr("Home") == "Home"
    assert i18n.tr("Hello {name}", name="World") == "Hello World"

    i18n.set_language("it")
    assert i18n.get_language() == "it"
    assert i18n.tr("Home") == "Home"
    assert i18n.tr("Help") == "Aiuto"
    assert i18n.tr("Hello {name}", name="World") == "Hello World"
    assert i18n.tr("An error occurred: {error}", error="404") == "Si è verificato un errore: 404"
    assert i18n.tr("Missing") == "Mancante"
    assert i18n.tr("Unknown translation test") == "Unknown translation test"
    assert i18n.tr("Missing {val}", val=1) == "Missing 1"
    assert i18n.tr("Missing {val}", other=1) == "Missing {val}"
    assert i18n.tr("Command Prompt") == "Prompt dei comandi"
    assert i18n.tr("N/A") == "N/D"
    assert i18n.tr("Version {version}", version="1.0") == "Versione 1.0"
    i18n.set_language("en")


def test_init_language(monkeypatch):
    from snappy.application import app

    monkeypatch.setattr(app.app_settings, "get", lambda _key: "it")
    i18n.init_language()
    assert i18n.get_language() == "it"
    i18n.set_language("en")


def test_all_static_tr_calls_exist_in_translations():
    root = Path(__file__).resolve().parents[2] / "snappy"
    missing: list[tuple[str, int, str]] = []
    for py_file in sorted(root.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "tr"
                and node.args
            ):
                try:
                    value = ast.literal_eval(node.args[0])
                except (ValueError, SyntaxError):
                    continue
                if isinstance(value, str) and value not in i18n._translations:
                    missing.append((py_file.relative_to(root).as_posix(), node.lineno, value))

    assert missing == []


def test_translations_have_italian_and_matching_placeholders():
    placeholder_re = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?:[^}]*)\}")
    for key, entry in i18n._translations.items():
        it_text = entry.get("it")
        assert isinstance(it_text, str) and it_text != ""
        en_text = entry.get("en", key)
        assert set(placeholder_re.findall(en_text)) == set(placeholder_re.findall(it_text))


def test_qt_italian_translator():
    from snappy.application.qt_i18n import _QFluentWidgetsItalianTranslator

    translator = _QFluentWidgetsItalianTranslator()
    assert translator.translate("SwitchButton", "On") == "Attivo"
    assert translator.translate("SwitchButton", "Off") == "Disattivo"
    assert translator.translate("MessageBoxBase", "Cancel") == "Annulla"
    assert translator.translate("EditMenu", "Copy") == "Copia"
    assert translator.translate("NavigationPanel", "Back") == "Indietro"


def test_format_long_datetime_uses_active_language(monkeypatch):
    from snappy.view.common.formatting import format_long_datetime

    monkeypatch.setattr("snappy.view.common.formatting.get_language", lambda: "it")
    it_formatted = format_long_datetime("2026-02-04T12:30:00")
    monkeypatch.setattr("snappy.view.common.formatting.get_language", lambda: "en")
    en_formatted = format_long_datetime("2026-02-04T12:30:00")

    assert it_formatted != "2026-02-04T12:30:00"
    assert en_formatted != "2026-02-04T12:30:00"
    assert it_formatted != en_formatted
    assert format_long_datetime("not-a-date") == "not-a-date"

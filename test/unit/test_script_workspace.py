from datetime import UTC, datetime
from types import SimpleNamespace

from PySide6.QtCore import Qt
from qfluentwidgets import FluentIcon, RoundMenu

from snappy.application.palette import AppColor
from snappy.domain import script_definitions as d
from snappy.view.script_card import ScriptIconTile
from snappy.view.script_workspace import ScriptWorkspace


def test_scripts_share_one_card_list_and_keep_card_actions(qtbot):
    now = datetime.now(UTC)
    manual = d.Script(
        "manual",
        "Manual",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("run", "Run command", command_id="cmd")),
        description="Build the release",
        icon=d.ScriptIcon.CLOCK,
        color=d.ScriptColor.AMBER,
    )
    mixed = d.Script(
        "mixed",
        "Mixed",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.AutomaticTrigger("auto", "Auto")),
        automatic_enabled=True,
    )
    page = ScriptWorkspace()
    qtbot.addWidget(page)
    page.update_scripts((manual, mixed), {"cmd": "Build"})

    assert page.window_name == "Scripts"
    assert page.window_subtitle == "Manage local scripts, commands and triggers."
    assert list(page.cards) == ["manual", "mixed"]
    assert page.card_layout.count() == 3  # Empty state plus both cards.
    assert page.cards["manual"].title.text() == "Manual"
    assert page.cards["manual"].subtitle.text() == "Build the release"
    assert page.cards["mixed"].subtitle.isHidden()
    tile = page.cards["manual"].findChild(ScriptIconTile)
    assert tile.icon is FluentIcon.HISTORY
    assert tile.color is AppColor.SCRIPT_AMBER
    assert page.cards["manual"].play_button.isHidden() is False
    assert page.cards["manual"].enable_switch is None
    assert page.cards["mixed"].manual_badge is not None
    assert page.cards["mixed"].automatic_badge is not None
    assert page.cards["mixed"].enable_switch.isChecked()
    card = page.cards["manual"]
    card.expand_button.setChecked(True)
    rows = {
        card.detail_grid.itemAtPosition(row, 0).widget().text(): card.detail_grid.itemAtPosition(
            row, 1
        )
        .widget()
        .text()
        for row in range(card.detail_grid.rowCount())
        if card.detail_grid.itemAtPosition(row, 0) is not None
    }
    assert not card.details.isHidden()
    assert rows["Triggers"] == "Play · Manual"
    assert rows["Actions"] == "1. Run command — Build"
    assert rows["Automatic starts"] == "Disabled"
    assert rows["Working directory"] == "Automatic working directory"
    assert rows["Author"] == "Ada"
    assert "Last execution" in rows

    requested = []
    page.play_requested.connect(requested.append)
    page.cards["manual"].play_button.click()
    assert requested == ["manual"]


def test_history_dialog_keeps_run_controls_and_individual_stop(qtbot):
    page = ScriptWorkspace()
    qtbot.addWidget(page)
    runs = (
        SimpleNamespace(
            id="first",
            script_id="job",
            started_at="2026-01-02T00:00:00+00:00",
            status="running",
            script_name="Build",
            trigger_name="Play",
        ),
        SimpleNamespace(
            id="second",
            script_id="job",
            started_at="2026-01-01T00:00:00+00:00",
            status="succeeded",
            script_name="Build",
            trigger_name="Play",
        ),
    )
    page.update_runs(runs, active_ids=("first",))
    page.open_history()
    assert page.run_list is not None
    assert page.stop is not None and page.detail is not None and page.dismiss is not None
    assert "Stopping" not in page.run_list.item(0).text()

    page.run_list.setCurrentRow(0)
    assert page.stop.isEnabled() and page.detail.isEnabled() and not page.dismiss.isEnabled()
    stopped = []
    page.stop_requested.connect(stopped.append)
    page.stop.click()
    assert stopped == ["first"]

    page.update_runs(runs, active_ids=("first",), active_phases={"first": "stopping"})
    assert "Stopping" in page.run_list.item(0).text()
    assert not page.stop.isEnabled()
    page.run_list.setCurrentRow(1)
    assert not page.stop.isEnabled() and page.dismiss.isEnabled()


def test_create_button_opens_menu_with_both_creation_paths(qtbot, monkeypatch):
    from snappy.application import i18n

    page = ScriptWorkspace()
    qtbot.addWidget(page)
    menu = page.create_button.menu()

    assert isinstance(menu, RoundMenu)
    custom, repository = menu.actions()
    assert custom.text() == "Custom script"
    assert repository.text() == "From repository"

    requests = []
    page.create_requested.connect(lambda: requests.append("custom"))
    page.template_requested.connect(lambda: requests.append("repository"))
    custom.trigger()
    repository.trigger()
    assert requests == ["custom", "repository"]

    opened = []
    monkeypatch.setattr(
        RoundMenu, "exec", lambda instance, *args, **kwargs: opened.append(instance)
    )
    page.show()
    qtbot.mouseClick(page.create_button, Qt.MouseButton.LeftButton)
    assert opened == [menu]
    page.close()

    monkeypatch.setattr(i18n, "_current_language", "it")
    italian_page = ScriptWorkspace()
    qtbot.addWidget(italian_page)
    custom, repository = italian_page.create_button.menu().actions()
    assert custom.text() == "Personalizzato"
    assert repository.text() == "Da repository"


def test_refresh_skips_deleted_card_controls(qtbot):
    import shiboken6

    now = datetime.now(UTC)
    script = d.Script(
        "manual",
        "Manual",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("run", "Run command", command_id="cmd")),
        description="Build the release",
        icon=d.ScriptIcon.CLOCK,
        color=d.ScriptColor.AMBER,
    )
    page = ScriptWorkspace()
    qtbot.addWidget(page)
    page.update_scripts((script,), {"cmd": "Build"})
    shiboken6.delete(page.cards["manual"].expand_button)

    page.update_scripts((script,), {"cmd": "Build"})

    assert list(page.cards) == ["manual"]

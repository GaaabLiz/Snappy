from datetime import UTC, datetime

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
    from snappy.model.script_management.execution_inspection import ExecutionInspection

    page = ScriptWorkspace()
    qtbot.addWidget(page)
    runs = (
        ExecutionInspection(
            id="first",
            script_id="job",
            started_at="2026-01-02T00:00:00+00:00",
            status="running",
            script_name="Build",
            trigger_name="Play",
        ),
        ExecutionInspection(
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
    dialog = page.history_dialog
    assert dialog.selected_id() == "first"
    assert dialog.stop.isEnabled() and dialog.dismiss.isHidden()
    stopped = []
    page.stop_requested.connect(stopped.append)
    dialog.stop.click()
    assert stopped == ["first"]

    page.update_runs(runs, active_ids=("first",), active_phases={"first": "stopping"})
    assert dialog.heading_badge.itemAt(0).widget().text() == "Stopping"
    assert not dialog.stop.isEnabled()
    page.open_history("second")
    assert page.history_dialog is dialog
    assert dialog.selected_id() == "second"
    assert dialog.stop.isHidden() and dialog.dismiss.isVisible()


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


def test_history_updates_selected_node_and_copies_error(qtbot):
    from dataclasses import replace

    from PySide6.QtWidgets import QApplication

    from snappy.model.script_management.execution_inspection import (
        ExecutionInspection,
        ExecutionNode,
    )

    page = ScriptWorkspace()
    qtbot.addWidget(page)
    node = ExecutionNode("command", "Build", "", "RunCommand", "running")
    run = ExecutionInspection("run", "job", "Package", "running", "", nodes=(node,))
    page.update_runs((run,), active_ids=(run.id,), terminals=((run.id, node.id),))
    page.open_history(run.id)
    dialog = page.history_dialog
    assert dialog.heading_badge.itemAt(0).widget().text() == "Running"
    assert dialog._sections[node.id][1]

    node = replace(node, status="failed", detail="File missing", output="stderr preview")
    page.update_runs((replace(run, status="failed", nodes=(node,)),))
    assert dialog.selected_id() == run.id
    assert dialog._sections[node.id][2].toggle.isChecked()
    dialog.copy_errors.click()
    assert QApplication.clipboard().text() == "Package\n\nBuild\nFile missing\nstderr preview"

    dialog.search.setText("unrelated")
    assert dialog.selected_id() is None
    page.open_history(run.id)
    assert dialog.selected_id() == run.id


def test_history_dialog_paginates_and_requests_only_selected_details(qtbot):
    from snappy.model.script_management.execution_history import ExecutionSummary

    started_at = datetime.now(UTC).isoformat()
    page = ScriptWorkspace()
    qtbot.addWidget(page)
    page.open_history()
    dialog = page.history_dialog
    requests = []
    pages = []
    dialog.detail_requested.connect(requests.append)
    dialog.page_requested.connect(lambda: pages.append(dialog.page_index))

    first = ExecutionSummary(
        "first", "job", "Build", "play", "Play", started_at, None, "succeeded", "", None, None
    )
    second = ExecutionSummary(
        "second", "job", "Build", "play", "Play", started_at, None, "succeeded", "", None, None
    )
    dialog.update_runs((first,), (), (), total_count=51, page_index=0)
    assert requests == ["first"]
    assert dialog.page_label.text() == "Page 1 of 2"

    dialog.next_page.click()
    assert pages == [1]
    assert dialog.selected_id() is None

    dialog.update_runs((second,), (), (), total_count=51, page_index=1)
    assert dialog.selected_id() == "second"
    assert requests == ["first", "second"]
    assert dialog.page_label.text() == "Page 2 of 2"

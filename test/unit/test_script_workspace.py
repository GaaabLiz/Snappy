from datetime import UTC, datetime
from types import SimpleNamespace

from snappy.domain import script_definitions as d
from snappy.view.script_workspace import ScriptWorkspace


def test_unified_list_and_targeted_run_controls(qtbot):
    now = datetime.now(UTC)
    script = d.Script(
        "job",
        "Mixed",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.AutomaticTrigger("auto", "Auto")),
        automatic_enabled=True,
    )
    page = ScriptWorkspace()
    qtbot.addWidget(page)
    page.update_scripts((script,), ("job", "job"))
    page.script_list.setCurrentRow(0)
    assert page.play.isEnabled()
    assert "Manual" in page.script_list.item(0).text()
    assert "Automatic" in page.script_list.item(0).text()
    runs = (
        SimpleNamespace(id="first", started_at="2026-01-01", status="running"),
        SimpleNamespace(id="second", started_at="2026-01-01", status="succeeded"),
    )
    page.update_runs(runs, active_ids=("first",), active_phases={"first": "stopping"})
    assert "Stopping" in page.run_list.item(0).text()
    page.run_list.setCurrentRow(0)
    assert page.stop.isEnabled() and not page.dismiss.isEnabled()
    stopped = []
    page.stop_requested.connect(stopped.append)
    page.stop.click()
    assert stopped == ["first"]
    page.run_list.setCurrentRow(1)
    assert not page.stop.isEnabled() and page.dismiss.isEnabled()
    page.update_runs(runs, active_ids=("first",))
    assert page.run_list.currentRow() == 1


def test_automatic_switch_is_per_script(qtbot):
    now = datetime.now(UTC)
    mixed = d.Script(
        "job",
        "Mixed",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.AutomaticTrigger("auto", "Auto")),
        automatic_enabled=True,
    )
    page = ScriptWorkspace()
    qtbot.addWidget(page)
    changes = []
    page.enabled_requested.connect(lambda identity, enabled: changes.append((identity, enabled)))
    page.update_scripts((mixed,))
    page.script_list.setCurrentRow(0)
    assert page.automatic.isEnabled() and page.automatic.isChecked()
    assert not changes
    page.automatic.setChecked(False)
    assert changes == [("job", False)]

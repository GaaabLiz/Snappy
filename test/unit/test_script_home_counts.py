from datetime import UTC, datetime
from types import SimpleNamespace

from snappy.controller.home import HomeController
from snappy.domain import script_definitions as d


def test_home_counts_mixed_script_in_both_categories():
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
    counts = []
    controller = SimpleNamespace(
        view=SimpleNamespace(set_script_counts=lambda *values: counts.append(values))
    )
    HomeController.update_script_definitions(controller, (script,))
    assert counts == [(1, 1)]

from pathlib import Path

from snappy.domain import script_definitions as d
from snappy.model.script_management.exchange_file import preview_exchange

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "script-exchange-examples"


def test_exchange_examples_cover_each_resource_and_sharing_mode():
    script_only = preview_exchange(EXAMPLES / "script-only.json").exchange
    assert isinstance(script_only.resource, d.Script)
    assert not script_only.commands and not script_only.variables

    script_with_dependencies = preview_exchange(EXAMPLES / "script-with-dependencies.json").exchange
    assert isinstance(script_with_dependencies.resource, d.Script)
    assert len(script_with_dependencies.commands) == 1
    assert len(script_with_dependencies.variables) == 1
    assert script_with_dependencies.variables[0].value is None
    assert script_with_dependencies.variables[0].history == ()

    command_only = preview_exchange(EXAMPLES / "command-only.json").exchange
    assert isinstance(command_only.resource, d.Command)
    assert not command_only.variables

    command_with_variables = preview_exchange(EXAMPLES / "command-with-variables.json").exchange
    assert isinstance(command_with_variables.resource, d.Command)
    assert len(command_with_variables.variables) == 1
    assert command_with_variables.variables[0].value is None

    omitted = preview_exchange(EXAMPLES / "variable-values-omitted.json").exchange.resource
    assert isinstance(omitted, d.Variable)
    assert omitted.value is None and omitted.history == ()

    selected = preview_exchange(EXAMPLES / "variable-values-selected.json").exchange.resource
    assert isinstance(selected, d.Variable)
    assert selected.value == "/tmp/report"
    assert selected.history == (d.PreviousValue("/tmp/previous-report", selected.modified_at),)

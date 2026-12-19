"""Sharing never includes variable values without an explicit selection."""

from dataclasses import replace

import pytest

from snappy.domain.script_definitions import PreviousValue
from snappy.model.script_management.exchange_preparation import VariableSharing, prepare_exchange
from snappy.model.script_management.serialization import deserialize_resource, serialize_resource
from test.unit.test_script_definitions import CMD, NOW, SCRIPT, VAR


def test_script_exchange_defaults_to_omitting_values_and_history():
    variable = replace(VAR, value="private", history=(PreviousValue("old secret", NOW),))
    exchange = prepare_exchange(SCRIPT, (CMD,), (variable,), include_dependencies=True)
    assert exchange.commands == (CMD,)
    assert exchange.variables[0].value is None and exchange.variables[0].history == ()
    data = serialize_resource(exchange)
    assert b"private" not in data and b"old secret" not in data
    assert deserialize_resource(data) == exchange


def test_explicit_choices_apply_to_current_and_individual_history_entries():
    variable = replace(
        VAR, value="current", history=(PreviousValue("first", NOW), PreviousValue("second", NOW))
    )
    result = prepare_exchange(
        CMD,
        variables=(variable,),
        include_dependencies=True,
        sharing={"ROOT": VariableSharing(True, (1,))},
    )
    assert result.variables[0].value == "current"
    assert tuple(item.value for item in result.variables[0].history) == ("second",)
    assert prepare_exchange(variable).resource.value is None


def test_missing_dependencies_and_invalid_choices_are_rejected():
    assert prepare_exchange(SCRIPT).resource == SCRIPT
    with pytest.raises(ValueError, match="command definition"):
        prepare_exchange(SCRIPT, include_dependencies=True)
    with pytest.raises(ValueError, match="variable definition"):
        prepare_exchange(CMD, include_dependencies=True)
    with pytest.raises(ValueError, match="history selection"):
        prepare_exchange(VAR, sharing={"ROOT": VariableSharing(history_indexes=(0,))})
    with pytest.raises(ValueError, match="unrelated"):
        prepare_exchange(VAR, sharing={"OTHER": VariableSharing()})


def test_current_value_requires_an_explicit_boolean_choice():
    with pytest.raises(TypeError, match="sharing choice"):
        prepare_exchange(VAR, sharing={"ROOT": VariableSharing(current="yes")})

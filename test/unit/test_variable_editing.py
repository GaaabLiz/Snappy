from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from snappy.domain.script_definitions import PreviousValue, Variable, VariableType
from snappy.model.script_management.variable_editing import compatible_history, update_variable

NOW = datetime(2026, 1, 1, tzinfo=UTC)
VAR = Variable(
    "PATH",
    VariableType.STRING,
    "Ada",
    NOW,
    NOW,
    value="old",
    history=(PreviousValue("old", NOW), PreviousValue(3, NOW)),
)


def test_edit_is_a_draft_and_records_change():
    edited = update_variable(
        VAR, value="", kind=VariableType.STRING, changed_at=NOW + timedelta(seconds=1)
    )
    assert VAR.value == "old"
    assert edited.value == "" and edited.history[-1].value == ""


def test_type_change_preserves_history_and_filters_suggestions():
    edited = update_variable(VAR, value="future/path", kind=VariableType.PATH, changed_at=NOW)
    assert edited.history[:2] == VAR.history
    assert [item.value for item in compatible_history(edited, VariableType.NUMBER)] == [3]
    assert [item.value for item in compatible_history(edited, VariableType.PATH)] == [
        "future/path",
        "old",
    ]


def test_invalid_number_is_not_a_valid_draft():
    with pytest.raises(ValueError):
        update_variable(VAR, value="abc", kind=VariableType.NUMBER, changed_at=NOW)


def test_history_suggestions_use_latest_timestamp_for_each_value():
    newer = NOW + timedelta(days=1)
    variable = replace(
        VAR,
        history=(
            PreviousValue("same", newer),
            PreviousValue("same", NOW),
            PreviousValue("other", NOW),
        ),
    )
    suggestions = compatible_history(variable, VariableType.STRING)
    assert [(item.value, item.changed_at) for item in suggestions] == [
        ("same", newer),
        ("other", NOW),
    ]

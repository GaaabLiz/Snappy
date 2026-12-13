"""Prepare variable edits without writing them to the definition store."""

from dataclasses import replace
from datetime import datetime

from snappy.domain.script_definitions import (
    PreviousValue,
    Variable,
    VariableType,
    validate_variable,
)


def update_variable(
    variable: Variable, *, value: str | int | float, kind: VariableType, changed_at: datetime
) -> Variable:
    """Return a draft; preserve history and record each actual value change.

    The caller can discard this immutable draft or save it with the original
    store revision. A path is a value here, so it need not exist yet.
    """
    history = variable.history
    if variable.value != value or type(variable.value) is not type(value):
        history = (*history, PreviousValue(value, changed_at))
    draft = replace(variable, type=kind, value=value, modified_at=changed_at, history=history)
    validate_variable(draft, local=True)
    return draft


def compatible_history(variable: Variable, kind: VariableType) -> tuple[PreviousValue, ...]:
    """Return previous values compatible with the selected type, newest first."""
    result = []
    for previous in reversed(variable.history):
        candidate = replace(variable, type=kind, value=previous.value)
        try:
            validate_variable(candidate, local=True)
        except ValueError:
            continue
        result.append(previous)
    return tuple(result)

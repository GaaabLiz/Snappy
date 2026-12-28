"""Resolve action fields from execution outputs."""

import json
from dataclasses import replace

from snappy.core.scripts import domain as d
from snappy.core.scripts.domain import NodeValueType as T
from snappy.core.scripts.graph import inputs
from snappy.model.script_management.execution_output import (
    LINKED_OUTPUT_LIMIT_MESSAGE,
    MAX_LINKED_OUTPUT_BYTES,
    FileBackedText,
)


def _noop():
    return None


def display_value(value):
    if isinstance(value, d.SnapshotValue):
        return value.snapshot.name
    if type(value) is bool:
        return json.dumps(value)
    return str(value)


def resolve_action(script, node, values, *, check_stop=None):
    if check_stop is None:
        check_stop = _noop
    changes = {}
    snapshot = None
    materialized_outputs = {}
    materialized_output_bytes = 0
    resolved_linked_text_characters = 0
    for binding in script.field_bindings:
        check_stop()
        if binding.node_id != node.id:
            continue
        resolved = []
        binding_uses_linked_text = False
        for part in binding.parts:
            check_stop()
            if isinstance(part, d.OutputReference):
                if part not in values:
                    raise ValueError(
                        f"Output {part.output} from node {part.node_id} is unavailable "
                        f"for {binding.field}"
                    )
                part = values[part]
                if isinstance(part, FileBackedText):
                    binding_uses_linked_text = True
                    if part not in materialized_outputs:
                        remaining_bytes = MAX_LINKED_OUTPUT_BYTES - materialized_output_bytes
                        if part.path.stat().st_size > remaining_bytes:
                            raise ValueError(LINKED_OUTPUT_LIMIT_MESSAGE)
                        materialized_outputs[part] = part.read(
                            check_stop, max_bytes=remaining_bytes
                        )
                        materialized_output_bytes += part.path.stat().st_size
                    part = materialized_outputs[part]
            resolved.append(part)
        target = inputs(node)[binding.field]
        text_parts = (
            tuple(map(display_value, resolved))
            if target is T.STRING or binding_uses_linked_text
            else ()
        )
        if binding_uses_linked_text:
            resolved_characters = sum(map(len, text_parts))
            if resolved_linked_text_characters + resolved_characters > MAX_LINKED_OUTPUT_BYTES:
                raise ValueError(LINKED_OUTPUT_LIMIT_MESSAGE)
            resolved_linked_text_characters += resolved_characters
        if target is T.STRING:
            value = "".join(text_parts)
        else:
            value = resolved[0]
        if binding.field == "path":
            changes["target"] = d.FileTarget(d.FileLocation.LOCAL, str(value))
        elif binding.field == "snapshot":
            snapshot = value
        else:
            changes[binding.field] = value
    return replace(node, **changes), snapshot

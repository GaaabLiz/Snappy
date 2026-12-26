"""Fixed port types, data graph validation, and field expression resolution."""

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import replace

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_output import (
    LINKED_OUTPUT_LIMIT_MESSAGE,
    MAX_LINKED_OUTPUT_BYTES,
    FileBackedText,
)

T = d.NodeValueType
FILE_ACTIONS = (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson)
INPUTS = {
    d.ShowAlert: {"message": T.STRING},
    d.ReplaceText: {"path": T.PATH, "find": T.STRING, "replacement": T.STRING},
    d.ReplaceRegex: {
        "path": T.PATH,
        "pattern": T.STRING,
        "replacement": T.STRING,
        "first_only": T.BOOLEAN,
    },
    d.SetIni: {"path": T.PATH, "section": T.STRING, "key": T.STRING, "value": T.STRING},
    d.SetJson: {"path": T.PATH, "key": T.STRING, "value": (T.STRING, T.NUMBER, T.BOOLEAN)},
    d.CreateBackup: {"snapshot": T.SNAPSHOT},
    d.ExtractZip: {"archive": T.PATH},
    d.ReplaceLocalEntry: {"source_directory": T.PATH},
}
REFERENCE_TOKEN = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")


def _noop():
    return None


def inputs(node):
    return INPUTS.get(type(node), {})


def outputs(node):
    if isinstance(node, d.InputNode):
        return {"value": node.value_type}
    if isinstance(node, d.RunCommand):
        return {"output": T.STRING, "exit_code": T.NUMBER}
    if isinstance(node, FILE_ACTIONS):
        return {"path": T.PATH, "changed": T.BOOLEAN}
    if isinstance(node, d.CreateBackup):
        return {"archive": T.PATH}
    if isinstance(node, d.ExtractZip):
        return {"directory": T.PATH}
    return {}


def compatible(source, target):
    if target is T.STRING:
        return True
    if isinstance(target, tuple):
        return source in target
    return source is target


def check_links(nodes, links):
    by_id = {node.id: (index, node) for index, node in enumerate(nodes)}
    seen = set()
    for link in links:
        source = by_id.get(link.source_id)
        target = by_id.get(link.target_id)
        if source is None or target is None or source[0] >= target[0]:
            raise ValueError("Data links must point from an earlier node to a later node")
        if link in seen:
            raise ValueError("Duplicate data link")
        seen.add(link)
        if not any(
            compatible(output, field)
            for output in outputs(source[1]).values()
            for field in inputs(target[1]).values()
        ):
            raise ValueError("These nodes have no compatible data ports")


def validate_graph(script):
    check_links(script.nodes, script.data_links)
    nodes = {node.id: node for node in script.nodes}
    seen = set()
    for binding in script.field_bindings:
        target = inputs(nodes.get(binding.node_id)).get(binding.field)
        key = (binding.node_id, binding.field)
        if target is None or key in seen:
            raise ValueError("Invalid or duplicate bound field")
        seen.add(key)
        refs = [part for part in binding.parts if isinstance(part, d.OutputReference)]
        if not refs or (target is not T.STRING and len(binding.parts) != 1):
            raise ValueError("This field requires one compatible output")
        for ref in refs:
            if d.DataLink(ref.node_id, binding.node_id) not in script.data_links:
                raise ValueError("Connect the output to this node before using it")
            output = outputs(nodes[ref.node_id]).get(ref.output)
            if output is None or not compatible(output, target):
                raise ValueError("The output type is incompatible with the field")


def aliases(script: d.Script) -> dict[d.OutputReference, str]:
    """Build readable tokens with stable disambiguation for repeated names."""
    names = {}
    used = set()
    for node in sorted(script.nodes, key=lambda node: node.id):
        if not outputs(node):
            continue
        ascii_name = unicodedata.normalize("NFKD", node.name).encode("ascii", "ignore").decode()
        base = re.sub(r"[^a-zA-Z0-9_]+", "_", ascii_name).strip("_").lower() or "node"
        name = base
        suffix = 2
        while name in used:
            name = f"{base}_{suffix}"
            suffix += 1
        used.add(name)
        for key in outputs(node):
            names[d.OutputReference(node.id, key)] = (
                name if isinstance(node, d.InputNode) else f"{name}.{key}"
            )
    return names


def available_outputs(script: d.Script, node: d.Node, field: str) -> dict[str, d.OutputReference]:
    target = inputs(node)[field]
    names = aliases(script)
    return {
        names[d.OutputReference(source.id, key)]: d.OutputReference(source.id, key)
        for source in script.nodes
        if d.DataLink(source.id, node.id) in script.data_links
        for key, value_type in outputs(source).items()
        if compatible(value_type, target)
    }


def parse_expression(
    text: str,
    options: Mapping[str, d.OutputReference],
    *,
    allow_unknown_literals: bool = False,
) -> tuple[str | d.OutputReference, ...]:
    """Parse link tokens, using backslash pairs to preserve literal separators.

    Before ``{{``, each pair of backslashes represents one literal backslash.
    An odd final backslash escapes the opening braces; an even run leaves a
    link token active. Backslashes elsewhere remain unchanged.
    """
    parts: list[str | d.OutputReference] = []
    literal: list[str] = []
    index = 0

    def append_reference(match):
        key = match.group(1)
        if key in options:
            if literal:
                parts.append("".join(literal))
                literal.clear()
            parts.append(options[key])
        elif allow_unknown_literals:
            literal.append(match.group(0))
        else:
            raise ValueError(f"Unknown or incompatible linked output: {key}")

    while index < len(text):
        if text[index] == "\\":
            end = index
            while end < len(text) and text[end] == "\\":
                end += 1
            count = end - index
            if not text.startswith("{{", end):
                literal.append("\\" * count)
                index = end
                continue
            literal.append("\\" * (count // 2))
            if count % 2:
                literal.append("{{")
                index = end + 2
                continue
            index = end

        if text.startswith("{{", index):
            match = REFERENCE_TOKEN.match(text, index)
            if match is None:
                literal.append("{{")
                index += 2
                continue
            append_reference(match)
            index = match.end()
            continue

        literal.append(text[index])
        index += 1

    if literal:
        parts.append("".join(literal))
    return tuple(parts)


def _render_literal(text: str, *, before_reference: bool) -> str:
    """Escape literal expression openers and trailing backslashes for one link."""
    rendered: list[str] = []
    index = 0
    while index < len(text):
        if text[index] == "\\":
            end = index
            while end < len(text) and text[end] == "\\":
                end += 1
            count = end - index
            if text.startswith("{{", end):
                rendered.append("\\" * (count * 2 + 1))
                rendered.append("{{")
                index = end + 2
                continue
            rendered.append("\\" * count)
            index = end
            continue
        if text.startswith("{{", index):
            rendered.append(r"\{{")
            index += 2
            continue
        rendered.append(text[index])
        index += 1

    value = "".join(rendered)
    if before_reference:
        trailing = re.search(r"\\+$", value)
        if trailing is not None:
            count = trailing.end() - trailing.start()
            value = value[: trailing.start()] + "\\" * (count * 2)
    return value


def render_expression(binding: d.FieldBinding, names: Mapping[d.OutputReference, str]) -> str:
    """Render a binding so parsing it again preserves every literal and link."""
    rendered: list[str] = []
    literal: list[str] = []
    for part in binding.parts:
        if isinstance(part, d.OutputReference):
            rendered.append(_render_literal("".join(literal), before_reference=True))
            literal.clear()
            rendered.append("{{" + names[part] + "}}")
        else:
            literal.append(part)
    rendered.append(_render_literal("".join(literal), before_reference=False))
    return "".join(rendered)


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

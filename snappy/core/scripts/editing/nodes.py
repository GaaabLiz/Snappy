"""Edit expressions and show available node outputs."""

import re
import unicodedata
from collections.abc import Mapping

from snappy.core.scripts import domain as d
from snappy.core.scripts.graph import compatible, inputs, outputs

REFERENCE_TOKEN = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")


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

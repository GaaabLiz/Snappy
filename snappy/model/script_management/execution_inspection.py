"""Read models for inspecting the definition and results captured by a run."""

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from snappy.domain import script_definitions as d
from snappy.model.script_management.serialization import deserialize_resource

if TYPE_CHECKING:
    from snappy.model.script_management.execution_history import HistoryEntry


@dataclass(frozen=True)
class ExecutionNode:
    id: str
    name: str
    description: str
    kind: str
    status: str
    detail: str = ""
    output: str = ""


@dataclass(frozen=True)
class ExecutionInspection:
    id: str
    script_id: str
    script_name: str
    status: str
    started_at: str
    trigger_name: str = ""
    finished_at: str | None = None
    working_directory: str = ""
    log_identifier: str | None = None
    nodes: tuple[ExecutionNode, ...] = ()
    context: str | None = None
    trigger_id: str = ""
    script: d.Script | None = None


def inspect_execution(entry: "HistoryEntry") -> ExecutionInspection:
    script = deserialize_resource(entry.script)
    results = {item["node_id"]: item for item in json.loads(entry.results)}
    nodes = []
    trigger_name = entry.trigger_id
    for node in script.nodes:
        result = results.get(node.id, {})
        if isinstance(node, d.Trigger):
            selected = node.id == entry.trigger_id
            status = "triggered" if selected else "not_triggered"
            if selected:
                trigger_name = node.name
        else:
            status = result.get("status", "waiting" if entry.status == "running" else "unknown")
            if entry.status == "interrupted" and status in ("waiting", "running"):
                status = "interrupted" if status == "running" else "skipped"
        nodes.append(
            ExecutionNode(
                node.id,
                result.get("node_name", node.name),
                node.description,
                type(node).__name__,
                status,
                result.get("detail", ""),
                result.get("output", ""),
            )
        )
    return ExecutionInspection(
        entry.id,
        script.id,
        script.name,
        entry.status,
        entry.started_at,
        trigger_name,
        entry.finished_at,
        entry.working_directory,
        entry.log_identifier,
        tuple(nodes),
        entry.context,
        entry.trigger_id,
        script,
    )

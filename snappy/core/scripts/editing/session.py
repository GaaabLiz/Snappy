"""Keep a script editor's unsaved changes separate from published definitions."""

from copy import deepcopy
from dataclasses import replace

from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.draft import DefinitionDraft
from snappy.core.scripts.definitions.store import definition_key
from snappy.core.scripts.graph import check_links
from snappy.core.scripts.validation import validate_structure


class ScriptEditingSession:
    """Edit one script and related resources in a private transactional draft.

    Node IDs, rather than display names, identify actions. ``save`` publishes
    the entire draft, then updates the editor's saved base without closing it.
    A failed or conflicting save leaves the current editor contents intact.
    """

    def __init__(self, draft: DefinitionDraft, script: d.Script):
        self.draft = draft
        self.original = deepcopy(script)
        self.script: d.Script = deepcopy(script)
        self.key = definition_key(script)
        self.is_new = self.key not in draft.base.definitions

    @property
    def dirty(self) -> bool:
        """Return whether the script or any associated resource has changed."""
        return (
            self.is_new
            or self.script != self.original
            or bool(self.draft.changes)
            or bool(self.draft.removals)
        )

    def update(self, **changes) -> None:
        """Update script fields without changing its stable identity."""
        if "id" in changes and changes["id"] != self.script.id:
            raise ValueError("The script identity cannot be changed")
        self.script = replace(self.script, **changes)

    def put_node(self, node: d.Node) -> None:
        """Append a node or replace the node with the same stable ID."""
        nodes = list(self.script.nodes)
        index = next((i for i, existing in enumerate(nodes) if existing.id == node.id), None)
        if index is None:
            nodes.append(node)
        else:
            nodes[index] = node
        self.update(nodes=tuple(nodes))

    def remove_node(self, node_id: str) -> None:
        """Remove a node from this draft without modifying saved data."""
        nodes = tuple(node for node in self.script.nodes if node.id != node_id)
        if len(nodes) == len(self.script.nodes):
            raise KeyError(node_id)
        fields = [
            f"{item.node_id}.{item.field}"
            for item in self.script.field_bindings
            if item.node_id != node_id
            and any(
                isinstance(part, d.OutputReference) and part.node_id == node_id
                for part in item.parts
            )
        ]
        if fields:
            raise ValueError(
                "Update the linked fields before removing this node: " + ", ".join(fields)
            )
        self.update(
            nodes=nodes,
            data_links=tuple(
                item
                for item in self.script.data_links
                if node_id not in (item.source_id, item.target_id)
            ),
            field_bindings=tuple(
                item for item in self.script.field_bindings if item.node_id != node_id
            ),
        )

    def move_node(self, node_id: str, offset: int) -> None:
        """Move a node by one place while preserving all node identities."""
        if offset not in (-1, 1):
            raise ValueError("Nodes can only move one position at a time")
        nodes = list(self.script.nodes)
        index = next((i for i, node in enumerate(nodes) if node.id == node_id), None)
        if index is None:
            raise KeyError(node_id)
        destination = index + offset
        if 0 <= destination < len(nodes):
            nodes[index], nodes[destination] = nodes[destination], nodes[index]
            self.update(nodes=tuple(nodes))

    def connect_data(self, source: str, target: str) -> bool:
        link = d.DataLink(source, target)
        links = self.script.data_links
        if link in links:
            return False
        nodes = list(self.script.nodes)
        positions = {node.id: index for index, node in enumerate(nodes)}
        if positions[source] > positions[target] and isinstance(
            nodes[positions[source]], d.InputNode
        ):
            # A newly added Input starts at the end of the sequence. Move it before its consumer.
            nodes.insert(positions[target], nodes.pop(positions[source]))
        check_links(nodes, (*links, link))
        self.update(nodes=tuple(nodes), data_links=(*links, link))
        return True

    def disconnect_data(self, source: str, target: str) -> list[str]:
        script = self.script
        fields = [
            item.field
            for item in script.field_bindings
            if item.node_id == target
            and any(
                isinstance(part, d.OutputReference) and part.node_id == source
                for part in item.parts
            )
        ]
        if fields:
            return fields
        self.update(
            data_links=tuple(
                link for link in script.data_links if link != d.DataLink(source, target)
            )
        )
        return []

    def swap_nodes(self, source_id: str, target_id: str) -> bool:
        nodes = list(self.script.nodes)
        positions = {node.id: index for index, node in enumerate(nodes)}
        if source_id not in positions or target_id not in positions or source_id == target_id:
            return False
        left, right = positions[source_id], positions[target_id]
        if isinstance(nodes[left], d.Trigger) != isinstance(nodes[right], d.Trigger):
            return False
        nodes[left], nodes[right] = nodes[right], nodes[left]
        check_links(nodes, self.script.data_links)
        self.update(nodes=tuple(nodes))
        return True

    def save(self, *, disable_automations: bool | None = None):
        """Validate and publish, keeping the editor and its new saved base open."""
        validate_structure(self.script)
        self.draft.put(self.script)
        result = self.draft.save(disable_automations=disable_automations)
        saved = self.draft.base.definitions[self.key].definition
        if not isinstance(saved, d.Script):
            raise TypeError("The saved definition is not a script")
        self.original = deepcopy(saved)
        self.script = deepcopy(self.original)
        self.is_new = False
        return result

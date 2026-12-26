"""Convert script definitions to and from versioned UTF-8 JSON bytes.

Serialization turns a Python definition into JSON; deserialization reads JSON
and reconstructs the definition. Both validate its structure without executing
commands, opening a catalogue, or reading or writing files. Dependency and
local-environment checks are separate functions in ``validation``.
"""

import json
from dataclasses import fields, is_dataclass
from datetime import datetime, timezone
from enum import StrEnum
from types import UnionType
from typing import get_args, get_origin, get_type_hints

from snappy.domain import script_definitions as d

SCHEMA_VERSION = 1
DATA_SCHEMA_VERSION = 2
_NODE_TYPES = {
    ("trigger", "manual"): d.ManualTrigger,
    ("trigger", "automatic"): d.AutomaticTrigger,
    ("action", "replace_text"): d.ReplaceText,
    ("action", "replace_regex"): d.ReplaceRegex,
    ("action", "set_ini"): d.SetIni,
    ("action", "set_json"): d.SetJson,
    ("action", "create_backup"): d.CreateBackup,
    ("action", "replace_local_entry"): d.ReplaceLocalEntry,
    ("action", "extract_zip"): d.ExtractZip,
    ("action", "install_snapshot"): d.InstallSnapshot,
    ("action", "run_command"): d.RunCommand,
    ("action", "show_alert"): d.ShowAlert,
    ("input", "prompt"): d.InputNode,
}
_RESOURCE_TYPES = {
    "variable": d.Variable,
    "command": d.Command,
    "script": d.Script,
    "repository": d.Repository,
}


def _json_value(value):
    if value is None or type(value) in (str, bool, int):
        return value
    if type(value) is float:
        import math

        if math.isfinite(value):
            return value
    if type(value) is list:
        return [_json_value(item) for item in value]
    if type(value) is dict and all(type(key) is str for key in value):
        return {key: _json_value(item) for key, item in value.items()}
    raise ValueError("Invalid JSON value")


def _encode(value):
    if isinstance(value, d.Node):
        matches = [
            (category, kind) for (category, kind), cls in _NODE_TYPES.items() if type(value) is cls
        ]
        if not matches:
            raise ValueError("Unknown node type")
        category, kind = matches[0]
        data = {field.name: _encode(getattr(value, field.name)) for field in fields(value)}
        if isinstance(value, d.CreateBackup):
            if value.source is not d.TargetSource.LOCAL_FOLDER:
                data.pop("local_folder")
                data.pop("backup_directory")
            if not value.include_previous_versions:
                data.pop("include_previous_versions")
        return {
            "id": data.pop("id"),
            "name": data.pop("name"),
            "description": data.pop("description"),
            "category": category,
            "type": kind,
            "parameters": data,
        }
    if isinstance(value, datetime):
        if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise ValueError("Timestamp must be UTC")
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, StrEnum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        result = {field.name: _encode(getattr(value, field.name)) for field in fields(value)}
        if isinstance(value, d.Variable) and value.value is None:
            result.pop("value")
        if isinstance(value, d.Script):
            for key in ("data_links", "field_bindings"):
                if not result[key]:
                    result.pop(key)
            if value.icon is d.ScriptIcon.AUTOMATIC:
                result.pop("icon")
            if value.color is d.ScriptColor.AUTOMATIC:
                result.pop("color")
        return result
    if isinstance(value, tuple):
        return [_encode(item) for item in value]
    return _json_value(value)


def _decode(value, annotation):
    origin = get_origin(annotation)
    if origin is UnionType:
        for member in get_args(annotation):
            try:
                return _decode(value, member)
            except (TypeError, ValueError):
                pass
        raise ValueError("Value does not match any permitted type")
    if annotation is object:
        return _json_value(value)
    if annotation is type(None):
        if value is None:
            return None
        raise ValueError("Expected null")
    if origin is tuple:
        if type(value) is not list:
            raise ValueError("Expected array")
        return tuple(_decode(item, get_args(annotation)[0]) for item in value)
    if annotation is d.Node:
        if type(value) is not dict or set(value) != {
            "id",
            "name",
            "description",
            "category",
            "type",
            "parameters",
        }:
            raise ValueError("Invalid node")
        try:
            cls = _NODE_TYPES[(value["category"], value["type"])]
        except (KeyError, TypeError) as error:
            raise ValueError("Unknown node type") from error
        if type(value["parameters"]) is not dict:
            raise ValueError("Invalid node parameters")
        data = dict(value["parameters"])
        if {"id", "name", "description"} & data.keys():
            raise ValueError("Node metadata in parameters")
        data.update({key: value[key] for key in ("id", "name", "description")})
        return _decode(data, cls)
    if annotation is datetime:
        if type(value) is not str or not value.endswith("Z"):
            raise ValueError("Expected UTC timestamp")
        try:
            parsed = datetime.fromisoformat(value[:-1] + "+00:00")
        except ValueError as error:
            raise ValueError("Invalid UTC timestamp") from error
        return parsed
    if isinstance(annotation, type) and issubclass(annotation, StrEnum):
        if type(value) is not str:
            raise ValueError("Expected enum string")
        return annotation(value)
    if isinstance(annotation, type) and is_dataclass(annotation):
        if type(value) is not dict:
            raise ValueError("Expected object")
        names = {field.name for field in fields(annotation)}
        optional = {"value"} if annotation is d.Variable else set()
        if (
            annotation is d.CreateBackup
            and value.get("source") != d.TargetSource.LOCAL_FOLDER.value
        ):
            optional = {"local_folder", "backup_directory", "include_previous_versions"}
        elif annotation is d.CreateBackup:
            optional = {"include_previous_versions"}
        if annotation is d.Script:
            optional = {"icon", "color", "data_links", "field_bindings"}
        if set(value) - names or names - set(value) - optional:
            raise ValueError(f"Invalid fields for {annotation.__name__}")
        if annotation is d.Variable and "value" in value and value["value"] is None:
            raise ValueError("An omitted value must not be null")
        hints = get_type_hints(annotation)
        return annotation(**{key: _decode(item, hints[key]) for key, item in value.items()})
    if annotation is float:
        if type(value) is float:
            return _json_value(value)
        raise ValueError("Expected float")
    if type(value) is not annotation:
        raise ValueError(f"Expected {annotation}")
    return value


def _data_ports(script):
    from snappy.model.script_management.node_data import inputs, outputs

    return {
        node.id: {
            "inputs": {
                field: [item.value for item in (types if isinstance(types, tuple) else (types,))]
                for field, types in inputs(node).items()
            },
            "outputs": {field: value.value for field, value in outputs(node).items()},
        }
        for node in script.nodes
    }


def _document(resource):
    if isinstance(resource, d.Exchange):
        content = _document(resource.resource)
        return {
            "schema_version": content["schema_version"],
            "resource_type": "exchange",
            "resource": content,
            "commands": [_document(item) for item in resource.commands],
            "variables": [_document(item) for item in resource.variables],
        }
    matches = [kind for kind, cls in _RESOURCE_TYPES.items() if type(resource) is cls]
    if not matches:
        raise ValueError("Unknown resource type")
    data_features = isinstance(resource, d.Script) and (
        resource.data_links
        or resource.field_bindings
        or any(
            isinstance(
                node,
                (d.InputNode, d.ShowAlert, d.InstallSnapshot, d.ExtractZip, d.ReplaceLocalEntry),
            )
            or isinstance(node, d.CreateBackup)
            and node.source is d.TargetSource.LOCAL_FOLDER
            for node in resource.nodes
        )
    )
    data = _encode(resource)
    if data_features:
        data["data_ports"] = _data_ports(resource)
    return {
        "schema_version": DATA_SCHEMA_VERSION if data_features else SCHEMA_VERSION,
        "resource_type": matches[0],
        "data": data,
    }


def _parse_document(raw):
    if (
        type(raw) is not dict
        or type(raw.get("schema_version")) is not int
        or raw["schema_version"] not in (SCHEMA_VERSION, DATA_SCHEMA_VERSION)
    ):
        raise ValueError("Unsupported schema version")
    kind = raw.get("resource_type")
    if kind == "exchange":
        if set(raw) != {"schema_version", "resource_type", "resource", "commands", "variables"}:
            raise ValueError("Invalid exchange fields")
        if type(raw["commands"]) is not list or type(raw["variables"]) is not list:
            raise ValueError("Invalid exchange dependencies")
        resource = _parse_document(raw["resource"])
        commands = tuple(_parse_document(item) for item in raw["commands"])
        variables = tuple(_parse_document(item) for item in raw["variables"])
        if (
            type(resource) not in (d.Variable, d.Command, d.Script)
            or any(type(x) is not d.Command for x in commands)
            or any(type(x) is not d.Variable for x in variables)
        ):
            raise ValueError("Invalid exchange resources")
        if raw["schema_version"] != raw["resource"]["schema_version"]:
            raise ValueError("Exchange version does not match the resource")
        return d.Exchange(resource, commands, variables)
    if (
        type(kind) is not str
        or kind not in _RESOURCE_TYPES
        or set(raw) != {"schema_version", "resource_type", "data"}
    ):
        raise ValueError("Unknown resource type or fields")
    data = raw["data"]
    if kind == "script" and raw["schema_version"] == DATA_SCHEMA_VERSION:
        if type(data) is not dict:
            raise ValueError("Invalid script data")
        data = dict(data)
        ports = data.pop("data_ports", None)
        resource = _decode(data, d.Script)
        if ports != _data_ports(resource):
            raise ValueError("Script data ports do not match the node types")
    else:
        resource = _decode(data, _RESOURCE_TYPES[kind])
    if _document(resource)["schema_version"] != raw["schema_version"]:
        raise ValueError("Resource does not match its schema version")
    return resource


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def deserialize_resource(data: bytes):
    """Read UTF-8 JSON bytes and return a structurally valid resource.

    Raises ValueError for unsupported versions, malformed JSON, unknown fields,
    or invalid definitions. Missing external dependencies are allowed here.
    """
    from snappy.model.script_management.validation import validate_structure

    if type(data) is not bytes:
        raise ValueError("Expected UTF-8 bytes")
    try:
        raw = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique_pairs,
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Invalid number")),
        )
        resource = _parse_document(raw)
        validate_structure(resource)
        return resource
    except (UnicodeError, RecursionError, TypeError, KeyError) as error:
        raise ValueError("Invalid script JSON") from error


def serialize_resource(resource) -> bytes:
    """Convert a definition into deterministic, structurally validated JSON bytes.

    The output has sorted keys, UTC timestamps, and a final newline. Variable
    values are included only if the caller explicitly retained them in the
    definition; use ``shared_variable`` when preparing a resource for sharing.
    """
    document = _document(resource)
    data = (
        json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode("utf-8")
    # Enforce the same contract for callers constructing dataclasses directly.
    if deserialize_resource(data) != resource:
        raise ValueError("Resource does not match schema")
    return data

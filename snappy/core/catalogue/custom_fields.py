"""Definitions of the custom fields available in the local Snappy profile."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class CustomField:
    key: str
    kind: Literal["text", "enum"] = "text"
    values: tuple[str, ...] = ()


def decode_custom_fields(raw: object) -> tuple[CustomField, ...]:
    """Read both the historical key list and the typed settings format."""
    if not isinstance(raw, list):
        return ()
    fields: dict[str, CustomField] = {}
    for entry in raw:
        if isinstance(entry, str):
            entry = {"key": entry, "type": "text"}
        if not isinstance(entry, dict):
            continue
        key = entry.get("key")
        if not isinstance(key, str) or not (key := key.strip()) or key in fields:
            continue
        if entry.get("type") == "text":
            fields[key] = CustomField(key)
        elif entry.get("type") == "enum":
            values = entry.get("values")
            if isinstance(values, list):
                options = tuple(
                    dict.fromkeys(v.strip() for v in values if isinstance(v, str) and v.strip())
                )
                if options:
                    fields[key] = CustomField(key, "enum", options)
    return tuple(fields.values())


def encode_custom_fields(fields: tuple[CustomField, ...]) -> list[dict[str, str | list[str]]]:
    """Serialize field definitions without mixing them with stored snapshot values."""
    encoded = []
    for field in fields:
        entry: dict[str, str | list[str]] = {"key": field.key, "type": field.kind}
        if field.kind == "enum":
            entry["values"] = list(field.values)
        encoded.append(entry)
    return encoded


def merge_custom_data(
    original: dict[str, str], updates: dict[str, str], removed: tuple[str, ...]
) -> dict[str, str]:
    """Preserve hidden fields on duplication and honor explicit removals."""
    values = original | updates
    for key in removed:
        values.pop(key, None)
    return values

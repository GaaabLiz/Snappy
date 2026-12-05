"""Update an existing root member with Python's JSON decoder."""

import json
import re

from snappy.application.i18n import tr
from snappy.model.script_management.domain import JsonReplacement

_WHITESPACE = re.compile(r"[ \t\r\n]*")


def _skip_whitespace(text: str, position: int = 0) -> int:
    match = _WHITESPACE.match(text, position)
    assert match is not None
    return match.end()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(tr("JSON contains a duplicate key."))
        result[key] = value
    return result


def _invalid_constant(_constant: str):
    raise ValueError(tr("JSON values must be finite."))


_DECODER = json.JSONDecoder(object_pairs_hook=_unique_object, parse_constant=_invalid_constant)


class JsonFileReplacer:
    """Replace one root value while preserving all other source formatting."""

    @staticmethod
    def validate(rule: JsonReplacement) -> str:
        if not rule.key or "\x00" in rule.key:
            raise ValueError(tr("Enter a JSON key."))
        try:
            value = rule.value.strip(" \t\r\n")
            _DECODER.decode(value)
            return value
        except (ValueError, RecursionError) as error:
            raise ValueError(tr("Enter a valid JSON value.")) from error

    def replace(self, text: str, rule: JsonReplacement) -> str:
        replacement = self.validate(rule)
        try:
            document = _DECODER.decode(text)
        except (ValueError, RecursionError) as error:
            raise ValueError(
                tr("Could not read the JSON file: {error}", error=str(error))
            ) from error
        if not isinstance(document, dict):
            raise ValueError(tr("The JSON file must contain an object at the root."))
        if rule.key not in document:
            raise ValueError(tr("The JSON key does not exist: {name}", name=rule.key))

        # A full parse above has already checked delimiters and key uniqueness.
        position = _skip_whitespace(text) + 1
        for key in document:
            start = _skip_whitespace(text, position)
            _, end = _DECODER.raw_decode(text, start)
            colon = _skip_whitespace(text, end)
            start = _skip_whitespace(text, colon + 1)
            _, end = _DECODER.raw_decode(text, start)
            if key == rule.key:
                return text[:start] + replacement + text[end:]
            position = _skip_whitespace(text, end) + 1
        raise AssertionError("Parsed JSON key was not found")

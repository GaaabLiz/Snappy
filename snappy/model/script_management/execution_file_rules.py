"""Apply the four script file actions to text without accessing the filesystem.

The library parsers preserve the rest of INI/JSON documents. Keeping this
transformation separate from publication lets the filesystem service validate
and stage a complete edit before changing the user's file.
"""

import json
from pathlib import Path

from pylizlib.core.data.ini import IniFileReplacer
from pylizlib.core.data.json import JsonFileReplacer
from pylizlib.core.data.text.replacement import (
    RegexReplacer,
    replace_literal_once,
    require_text_size,
)

from snappy.domain import script_definitions as d

# Limits apply to each file transformation, including regular expressions.
DEFAULT_REGEX_TIMEOUT_SECONDS = 2
MAX_REPLACEMENT_SIZE = 8 * 1024 * 1024


def transform_file_action(
    action: d.Action,
    text: str,
    path: Path,
    *,
    max_size: int = MAX_REPLACEMENT_SIZE,
    regex_timeout: float = DEFAULT_REGEX_TIMEOUT_SECONDS,
) -> str:
    """Return the edited text for one file action, or raise without writing.

    Literal replacement requires exactly one match. Regex replacement honours
    the first/all setting. Structured edits only change an existing key; JSON
    values are encoded from their native type and cannot contain NaN or infinity.
    """
    require_text_size(len(text), max_size)
    if isinstance(action, d.ReplaceText):
        if not action.find or "\0" in action.find + action.replacement:
            raise ValueError("A non-empty text without NUL characters is required")
        return replace_literal_once(text, action.find, action.replacement)
    if isinstance(action, d.ReplaceRegex):
        if "\0" in action.pattern + action.replacement:
            raise ValueError("NUL characters are not allowed")
        RegexReplacer.validate(action.pattern, action.replacement)
        return RegexReplacer.replace(
            text,
            action.pattern,
            action.replacement,
            first_only=action.first_only,
            max_size=max_size,
            timeout=regex_timeout,
        )
    if isinstance(action, d.SetIni):
        if path.suffix.lower() != ".ini":
            raise ValueError("Choose an INI file")
        return IniFileReplacer.replace(text, action.section, action.key, action.value)
    if isinstance(action, d.SetJson):
        if path.suffix.lower() != ".json":
            raise ValueError("Choose a JSON file")
        value = json.dumps(action.value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        return JsonFileReplacer.replace(text, action.key, value)
    raise ValueError("Unsupported file action")

"""Translate Snappy replacement rules into pylizlib text transformations."""

from pathlib import Path

from pylizlib.core.data.ini import IniFileReplacer
from pylizlib.core.data.json import JsonFileReplacer
from pylizlib.core.data.structured_text import StructuredTextError
from pylizlib.core.data.text.replacement import (
    RegexReplacer,
    TextReplacementLimitError,
    replace_literal_once,
    require_text_size,
)

from snappy.application.i18n import tr
from snappy.domain.scripts import (
    IniReplacement,
    JsonReplacement,
    LiteralReplacement,
    RegexReplacement,
    ReplaceText,
)

DEFAULT_REGEX_TIMEOUT_SECONDS = 2
MAX_REPLACEMENT_SIZE = 8 * 1024 * 1024


def validate_replacement(action: ReplaceText) -> None:
    """Validate the rule shape and structured-document requirements."""
    rule = action.rule
    if isinstance(rule, LiteralReplacement):
        if not rule.find or "\x00" in rule.find + rule.replacement:
            raise ValueError(tr("Enter a file and text to find."))
    elif isinstance(rule, RegexReplacement):
        if "\x00" in rule.pattern + rule.replacement:
            raise ValueError(tr("The script requires a text file."))
        try:
            RegexReplacer.validate(rule.pattern, rule.replacement)
        except StructuredTextError as error:
            raise ValueError(tr(error.template, **error.values)) from error
    else:
        _validate_structured_replacement(action.path, rule)


def _validate_structured_replacement(path: str, rule: IniReplacement | JsonReplacement) -> None:
    try:
        if isinstance(rule, IniReplacement):
            _require_extension(path, ".ini")
            IniFileReplacer.validate(rule.section, rule.key, rule.value)
        else:
            _require_extension(path, ".json")
            JsonFileReplacer.validate(rule.key, rule.value)
    except StructuredTextError as error:
        raise ValueError(tr(error.template, **error.values)) from error


def _replace_structured_text(text: str, rule: IniReplacement | JsonReplacement) -> str:
    try:
        if isinstance(rule, IniReplacement):
            return IniFileReplacer.replace(text, rule.section, rule.key, rule.value)
        return JsonFileReplacer.replace(text, rule.key, rule.value)
    except StructuredTextError as error:
        raise ValueError(tr(error.template, **error.values)) from error


def _require_extension(path: str, suffix: str) -> None:
    if Path(path).suffix.lower() != suffix:
        raise ValueError(tr("Choose a {extension} file.", extension=suffix))


def updated_text(
    text: str,
    action: ReplaceText,
    *,
    max_size: int | None = None,
    regex_timeout_seconds: float | None = None,
) -> str:
    """Apply one Snappy rule, translating library errors for the UI."""
    max_size = MAX_REPLACEMENT_SIZE if max_size is None else max_size
    regex_timeout_seconds = (
        DEFAULT_REGEX_TIMEOUT_SECONDS
        if regex_timeout_seconds is None
        else regex_timeout_seconds
    )
    validate_replacement(action)
    rule = action.rule
    try:
        require_text_size(len(text), max_size)
        if isinstance(rule, (IniReplacement, JsonReplacement)):
            return _replace_structured_text(text, rule)
        if isinstance(rule, RegexReplacement):
            return RegexReplacer.replace(
                text,
                rule.pattern,
                rule.replacement,
                first_only=rule.first_only,
                max_size=max_size,
                timeout=regex_timeout_seconds,
            )
        return replace_literal_once(text, rule.find, rule.replacement)
    except StructuredTextError as error:
        raise ValueError(tr(error.template, **error.values)) from error
    except TextReplacementLimitError as error:
        raise ValueError(replacement_limit_message(max_size)) from error


def replacement_limit_message(max_size: int) -> str:
    """Format the configured per-file text replacement limit for user-facing errors."""
    size_mib = f"{max_size / (1024 * 1024):g}"
    return tr("Text replacements are limited to {size} MiB per file.", size=size_mib)

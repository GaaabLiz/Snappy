"""Validate and apply replacement rules independently of file I/O."""

import re
from pathlib import Path
from time import monotonic

import regex

from snappy.application.i18n import tr
from snappy.model.script_management.domain import (
    IniReplacement,
    JsonReplacement,
    LiteralReplacement,
    RegexReplacement,
    ReplaceText,
)
from snappy.model.script_management.replacement.ini_file import IniFileReplacer
from snappy.model.script_management.replacement.json_file import JsonFileReplacer

_REGEX_TIMEOUT_SECONDS = 2
MAX_REPLACEMENT_SIZE = 8 * 1024 * 1024


def require_replacement_size(size: int) -> None:
    if size > MAX_REPLACEMENT_SIZE:
        raise ValueError(tr("Text replacements are limited to 8 MiB per file."))


class _NoRegexMatch(ValueError):
    pass


class RegexReplacer:
    @staticmethod
    def validate(rule: RegexReplacement) -> None:
        if not rule.pattern:
            raise ValueError(tr("Enter a regular expression."))
        try:
            # Use the same time-bounded engine as execution.
            regex.sub(rule.pattern, rule.replacement, "", count=1, timeout=_REGEX_TIMEOUT_SECONDS)
        except TimeoutError as error:
            raise ValueError(tr("The replacement regular expression timed out.")) from error
        except (regex.error, IndexError, OverflowError, RecursionError) as error:
            raise ValueError(tr("Invalid regular expression: {error}", error=str(error))) from error

    @staticmethod
    def replace(text: str, rule: RegexReplacement) -> str:
        try:
            parts = []
            end = 0
            size = len(text)
            deadline = monotonic() + _REGEX_TIMEOUT_SECONDS
            for match in regex.finditer(rule.pattern, text, timeout=_REGEX_TIMEOUT_SECONDS):
                if monotonic() > deadline:
                    raise TimeoutError
                replacement = match.expand(rule.replacement)
                size += len(replacement) - (match.end() - match.start())
                require_replacement_size(size)
                parts.extend((text[end : match.start()], replacement))
                end = match.end()
                if rule.first_only:
                    break
        except TimeoutError as error:
            raise ValueError(tr("The replacement regular expression timed out.")) from error
        except (regex.error, IndexError, OverflowError) as error:
            raise ValueError(tr("Invalid regular expression: {error}", error=str(error))) from error
        if not parts:
            raise _NoRegexMatch(tr("The regular expression found no matches."))
        parts.append(text[end:])
        return "".join(parts)


def validate_replacement(action: ReplaceText) -> None:
    rule = action.rule
    if isinstance(rule, LiteralReplacement):
        if not rule.find or "\x00" in rule.find + rule.replacement:
            raise ValueError(tr("Enter a file and text to find."))
    elif isinstance(rule, RegexReplacement):
        if "\x00" in rule.pattern + rule.replacement:
            raise ValueError(tr("The script requires a text file."))
        RegexReplacer.validate(rule)
    elif isinstance(rule, IniReplacement):
        _require_extension(action.path, ".ini")
        IniFileReplacer.validate(rule)
    else:
        _require_extension(action.path, ".json")
        JsonFileReplacer.validate(rule)


def _require_extension(path: str, suffix: str) -> None:
    if Path(path).suffix.lower() != suffix:
        raise ValueError(tr("Choose a {extension} file.", extension=suffix))


def updated_text(text: str, action: ReplaceText) -> str:
    require_replacement_size(len(text))
    validate_replacement(action)
    rule = action.rule
    if isinstance(rule, IniReplacement):
        return IniFileReplacer().replace(text, rule)
    if isinstance(rule, JsonReplacement):
        return JsonFileReplacer().replace(text, rule)

    # Keep CRLF for legacy patterns. Patterns that explicitly match CR can
    # intentionally change the original line endings.
    crlf = "\r\n" in text and "\n" not in text.replace("\r\n", "")
    source = text.replace("\r\n", "\n") if crlf else text
    if isinstance(rule, RegexReplacement):
        if "\r" in rule.pattern or re.search(
            r"(?<!\\)(?:\\\\)*\\(?:r|x0[dD]|u000[dD]|015)", rule.pattern
        ):
            return RegexReplacer.replace(text, rule)
        updated = RegexReplacer.replace(source, rule)
    else:
        search = rule.find.replace("\r\n", "\n")
        replacement = rule.replacement.replace("\r\n", "\n")
        index = source.find(search)
        if index < 0 or source.find(search, index + 1) != -1:
            raise ValueError(tr("The text to replace must appear exactly once."))
        updated = source[:index] + replacement + source[index + len(search) :]
    return updated.replace("\r\n", "\n").replace("\n", "\r\n") if crlf else updated

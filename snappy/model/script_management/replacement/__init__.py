"""Validate and apply replacement rules independently of file I/O."""

import re
from io import StringIO
from pathlib import Path
from time import monotonic

import regex
from pylizlib.core.data.ini import IniFileReplacer
from pylizlib.core.data.json import JsonFileReplacer
from pylizlib.core.data.structured_text import StructuredTextError

from snappy.application.i18n import tr
from snappy.domain.scripts import (
    IniReplacement,
    JsonReplacement,
    LiteralReplacement,
    RegexReplacement,
    ReplaceText,
)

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
            pattern = re.compile(rule.pattern)
            names = {index: name for name, index in pattern.groupindex.items()}
            # Validate references with the same group layout without running the user pattern.
            groups = "".join(
                f"(?P<{names[index]}>)" if index in names else "()"
                for index in range(1, pattern.groups + 1)
            )
            re.compile(groups).sub(rule.replacement, "", count=1)
        except (re.error, IndexError, OverflowError, RecursionError) as error:
            raise ValueError(tr("Invalid regular expression: {error}", error=str(error))) from error

    @staticmethod
    def replace(text: str, rule: RegexReplacement) -> str:
        try:
            output = StringIO()
            found = False
            end = 0
            size = len(text)
            deadline = monotonic() + _REGEX_TIMEOUT_SECONDS
            require_replacement_size(len(rule.replacement))
            references = rule.replacement.count("\\")
            for match in regex.finditer(rule.pattern, text, timeout=_REGEX_TIMEOUT_SECONDS):
                if monotonic() > deadline:
                    raise TimeoutError
                if references:
                    capture_length = max((end - start for start, end in match.regs), default=0)
                    require_replacement_size(len(rule.replacement) + references * capture_length)
                replacement = match.expand(rule.replacement)
                size += len(replacement) - (match.end() - match.start())
                require_replacement_size(size)
                found = True
                output.write(text[end : match.start()])
                output.write(replacement)
                end = match.end()
                if rule.first_only:
                    break
        except TimeoutError as error:
            raise ValueError(tr("The replacement regular expression timed out.")) from error
        except (regex.error, IndexError, OverflowError) as error:
            raise ValueError(tr("Invalid regular expression: {error}", error=str(error))) from error
        if not found:
            raise _NoRegexMatch(tr("The regular expression found no matches."))
        output.write(text[end:])
        return output.getvalue()


def validate_replacement(action: ReplaceText) -> None:
    rule = action.rule
    if isinstance(rule, LiteralReplacement):
        if not rule.find or "\x00" in rule.find + rule.replacement:
            raise ValueError(tr("Enter a file and text to find."))
    elif isinstance(rule, RegexReplacement):
        if "\x00" in rule.pattern + rule.replacement:
            raise ValueError(tr("The script requires a text file."))
        RegexReplacer.validate(rule)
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


def updated_text(text: str, action: ReplaceText) -> str:
    require_replacement_size(len(text))
    validate_replacement(action)
    rule = action.rule
    if isinstance(rule, (IniReplacement, JsonReplacement)):
        return _replace_structured_text(text, rule)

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

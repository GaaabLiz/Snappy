"""Update one option in a section with Python's ConfigParser."""

import configparser
import io
import re

from snappy.application.i18n import tr
from snappy.model.script_management.domain import IniReplacement


def _parse(text: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(text)
    except configparser.Error as error:
        raise ValueError(tr("Could not read the INI file: {error}", error=str(error))) from error
    return parser


def _contents(parser: configparser.ConfigParser) -> dict[str, dict[str, str]]:
    return {section: dict(parser[section]) for section in parser}


def _line_end(line: str) -> str:
    return line[len(line.rstrip("\r\n")) :]


class IniFileReplacer:
    """Change one explicit option and keep unrelated lines and comments intact."""

    @staticmethod
    def validate(rule: IniReplacement) -> None:
        if not rule.section.strip() or not rule.key.strip():
            raise ValueError(tr("Enter an INI section and key."))
        if any(character in rule.section + rule.key + rule.value for character in "\r\n\x00"):
            raise ValueError(tr("INI replacements must be single-line text."))

    def replace(self, text: str, rule: IniReplacement) -> str:
        self.validate(rule)
        parser = _parse(text)
        if rule.section not in parser or not parser.has_option(rule.section, rule.key):
            raise ValueError(tr("The INI section or key does not exist."))
        parser.set(rule.section, rule.key, rule.value)

        # Let ConfigParser serialize the new value. Keep the existing separator and spacing.
        entry = configparser.ConfigParser(interpolation=None)
        entry[rule.section] = {rule.key: rule.value}
        output = io.StringIO()
        entry.write(output)
        value = output.getvalue().split("\n")[1].partition(" = ")[2]

        updated = self._update_source(text, rule, value, parser)
        if updated is None:
            raise ValueError(tr("The INI key is inherited or cannot be updated in place."))
        return updated

    @staticmethod
    def _update_source(
        text: str, rule: IniReplacement, value: str, parser: configparser.ConfigParser
    ) -> str | None:
        lines = text.splitlines(keepends=True)
        section = ""
        key = re.compile(rf"([ \t]*{re.escape(rule.key)}[ \t]*[=:][ \t]*)", re.IGNORECASE)
        for index, line in enumerate(lines):
            stripped = line.strip()
            if header := parser.SECTCRE.match(stripped):
                section = header["header"]
            if section != rule.section or not (match := key.match(line)):
                continue
            indent = len(line) - len(line.lstrip())
            end = index + 1
            keep = []
            while end < len(lines):
                following = lines[end]
                stripped = following.strip()
                if not stripped or stripped.startswith(("#", ";")):
                    keep.append(following)
                elif len(following) - len(following.lstrip()) <= indent:
                    break
                end += 1
            updated = "".join(
                [*lines[:index], match[1] + value + _line_end(line), *keep, *lines[end:]]
            )
            if _contents(_parse(updated)) == _contents(parser):
                return updated
        return None

from pathlib import Path

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_file_rules import transform_file_action


def test_literal_requires_one_match():
    action = d.ReplaceText("a", "Text", find="old", replacement="new")
    assert transform_file_action(action, "old text", Path("x.txt")) == "new text"
    for value in ("absent", "old old"):
        with pytest.raises(ValueError):
            transform_file_action(action, value, Path("x.txt"))


def test_regex_first_and_all():
    from dataclasses import replace

    action = d.ReplaceRegex("a", "Regex", pattern=r"\d+", replacement="X")
    assert transform_file_action(action, "1 22", Path("x.txt")) == "X 22"
    assert transform_file_action(replace(action, first_only=False), "1 22", Path("x.txt")) == "X X"
    with pytest.raises(ValueError):
        transform_file_action(replace(action, pattern="["), "1", Path("x.txt"))


def test_ini_preserves_surrounding_format():
    action = d.SetIni("a", "INI", section="main", key="key", value="new")
    assert transform_file_action(action, "[main]\nkey = old\n; comment\n", Path("x.ini")) == (
        "[main]\nkey = new\n; comment\n"
    )
    with pytest.raises(ValueError):
        transform_file_action(action, "[main]\nother=1\n", Path("x.ini"))


def test_json_preserves_format_and_value_type():
    action = d.SetJson("a", "JSON", key="key", value={"ok": True})
    source = '{\n  "key": 1,\n  "other": "yes"\n}\n'
    expected = '{\n  "key": {"ok":true},\n  "other": "yes"\n}\n'
    assert transform_file_action(action, source, Path("x.json")) == expected
    for value in ('{"other":1}', "{broken"):
        with pytest.raises(ValueError):
            transform_file_action(action, value, Path("x.json"))


def test_size_limit_applies_to_input():
    action = d.ReplaceText("a", "Text", find="old", replacement="new")
    with pytest.raises(ValueError):
        transform_file_action(action, "old exceeds limit", Path("x.txt"), max_size=4)

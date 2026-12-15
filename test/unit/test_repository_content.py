"""Repository validation never imports or executes template contents."""

from dataclasses import replace

import pytest

from snappy.model.script_management.repository_content import read_repository
from snappy.model.script_management.serialization import serialize_resource
from test.unit.test_script_definitions import CMD, REPO, SCRIPT, VAR


def put(root, path, item):
    destination = root / path
    destination.parent.mkdir(exist_ok=True)
    destination.write_bytes(serialize_resource(item))


def test_templates_report_missing_references_without_rejecting_repository(tmp_path):
    put(tmp_path, "repo.json", REPO)
    put(tmp_path, "scripts/template.json", SCRIPT)
    content = read_repository(tmp_path)
    assert content.metadata == REPO
    assert content.scripts == (SCRIPT,)
    assert [(item.owner, item.kind, item.identity) for item in content.missing] == [
        (SCRIPT.id, "command", CMD.id)
    ]
    put(tmp_path, "commands/cmd.json", CMD)
    content = read_repository(tmp_path)
    assert [(item.owner, item.kind, item.identity) for item in content.missing] == [
        (CMD.id, "variable", VAR.key)
    ]
    put(tmp_path, "variables/root.json", VAR)
    assert read_repository(tmp_path).missing == ()


@pytest.mark.parametrize("foreign", ["README.md", ".gitmodules", "scripts/extra.txt"])
def test_rejects_unexpected_files(tmp_path, foreign):
    put(tmp_path, "repo.json", REPO)
    file = tmp_path / foreign
    file.parent.mkdir(exist_ok=True)
    file.write_text("foreign")
    with pytest.raises(ValueError):
        read_repository(tmp_path)


def test_rejects_colliding_names(tmp_path, monkeypatch):
    from snappy.model.script_management.repository_content import _children

    put(tmp_path, "scripts/A.json", SCRIPT)
    directory = tmp_path / "scripts"
    original_iterdir = type(directory).iterdir
    monkeypatch.setattr(
        type(directory),
        "iterdir",
        lambda path: (
            iter((path / "A.json", path / "a.json"))
            if path == directory
            else original_iterdir(path)
        ),
    )
    with pytest.raises(ValueError, match="Colliding"):
        _children(directory)


def test_rejects_symlink(tmp_path):
    put(tmp_path, "repo.json", REPO)
    put(tmp_path, "scripts/A.json", SCRIPT)
    (tmp_path / "scripts" / "link.json").symlink_to(tmp_path / "scripts" / "A.json")
    with pytest.raises(ValueError, match="Links"):
        read_repository(tmp_path)


def test_rejects_wrong_type_duplicate_identity_and_invalid_json(tmp_path):
    put(tmp_path, "repo.json", REPO)
    put(tmp_path, "commands/a.json", SCRIPT)
    with pytest.raises(ValueError, match="Incorrect resource type"):
        read_repository(tmp_path)
    put(tmp_path, "commands/a.json", CMD)
    put(tmp_path, "commands/b.json", replace(CMD, name="Duplicate"))
    with pytest.raises(ValueError, match="Duplicate"):
        read_repository(tmp_path)
    (tmp_path / "commands" / "b.json").write_bytes(b"not json")
    with pytest.raises(ValueError, match="Invalid repository file"):
        read_repository(tmp_path)

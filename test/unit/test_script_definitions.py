import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.serialization import deserialize_resource, serialize_resource
from snappy.model.script_management.validation import (
    find_local_problems,
    find_reference_problems,
    validate_event_context,
    validate_filenames,
    validate_structure,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="")
CMD = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh", ("ROOT",))
TARGET = d.FileTarget(d.FileLocation.WORKING_DIRECTORY, "output/config.json")
NODES = (
    d.ManualTrigger("play", "Play"),
    d.AutomaticTrigger("auto", "Installed", event=d.EventType.SNAPSHOT_INSTALLED),
    d.RunCommand("cli", "Command", command_id="cmd"),
    d.ReplaceText("text", "Text", target=TARGET, find="before", replacement="after"),
    d.ReplaceRegex(
        "regex", "Regex", target=TARGET, pattern="a+", replacement="b", first_only=False
    ),
    d.SetIni("ini", "INI", target=TARGET, section="main", key="key", value="value"),
    d.SetJson("json", "JSON", target=TARGET, key="enabled", value={"items": [True, 4, None]}),
    d.CreateBackup(
        "backup", "Backup", source=d.TargetSource.EVENT, backup_type=d.BackupType.LOCAL_FOLDERS
    ),
)
SCRIPT = d.Script(
    "script",
    "Example",
    "Ada",
    NOW,
    NOW,
    NODES[:-1],
    provenance=d.Provenance("repo", "template", "abc123"),
)
REPO = d.Repository("Shared", NOW, NOW, "Templates")


@pytest.mark.parametrize("resource", [VAR, CMD, SCRIPT, REPO, d.Exchange(SCRIPT, (CMD,), (VAR,))])
def test_resource_round_trip(resource):
    data = serialize_resource(resource)
    assert deserialize_resource(data) == resource
    assert serialize_resource(deserialize_resource(data)) == data
    assert data.decode("utf-8").endswith("\n")


@pytest.mark.parametrize("node", NODES)
def test_every_node_round_trip(node):
    script = replace(SCRIPT, nodes=(node,))
    assert deserialize_resource(serialize_resource(script)).nodes == (node,)


def test_action_order_and_ids_survive():
    assert [n.id for n in deserialize_resource(serialize_resource(SCRIPT)).nodes] == [
        n.id for n in SCRIPT.nodes
    ]


def test_export_omitted_value_empty_and_selected_history():
    var = replace(VAR, history=(d.PreviousValue("old", NOW), d.PreviousValue(42, NOW)))
    shared = d.shared_variable(var, history_indices=(1,))
    data = json.loads(serialize_resource(shared))
    assert "value" not in data["data"]
    assert deserialize_resource(serialize_resource(shared)).history == (d.PreviousValue(42, NOW),)
    assert (
        json.loads(serialize_resource(d.shared_variable(var, include_value=True)))["data"]["value"]
        == ""
    )
    assert any(i.code == "missing_value" for i in find_local_problems(shared))
    assert not find_local_problems(var)


def test_variable_keys_accept_shell_identifier_case():
    variable = replace(VAR, key="serial")
    command = replace(CMD, variables=("serial",))
    validate_structure(variable)
    validate_structure(command)


@pytest.mark.parametrize("key", ["", "9serial", "serial-id", "serial.name"])
def test_variable_keys_reject_invalid_shell_identifiers(key):
    with pytest.raises(ValueError, match="Invalid variable key"):
        validate_structure(replace(VAR, key=key))


@pytest.mark.parametrize("value", [True, float("nan"), "42"])
def test_invalid_number(value):
    with pytest.raises(ValueError):
        serialize_resource(replace(VAR, type=d.VariableType.NUMBER, value=value))


def test_naive_timestamp_is_rejected():
    with pytest.raises(ValueError, match="UTC"):
        serialize_resource(replace(VAR, created_at=datetime(2026, 1, 1)))


def test_template_missing_dependencies_is_structurally_valid():
    assert deserialize_resource(serialize_resource(SCRIPT)) == SCRIPT
    assert {issue.code for issue in find_reference_problems(SCRIPT)} == {"missing_command"}
    assert {issue.code for issue in find_local_problems(SCRIPT, (CMD,), ())} == {"missing_variable"}
    assert not find_local_problems(SCRIPT, (CMD,), (VAR,), available_shells={("sh", "/bin/sh")})


def test_manual_cannot_use_installation_associations():
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "config.json",
        d.AssociationSource.INSTALLATION,
        folder_id="folder",
    )
    action = d.ReplaceText("edit", "Edit", target=target, find="x")
    script = replace(SCRIPT, nodes=(NODES[0], NODES[1], action))
    problems = find_local_problems(script)
    assert [(i.trigger_id, i.node_id) for i in problems] == [("play", "edit")]


def test_mixed_script_configured_snapshot_is_compatible():
    trigger = replace(NODES[1], catalogue_scope=d.CatalogueScope.SELECTED, catalogue_id="catalogue")
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "x.ini",
        d.AssociationSource.CONFIGURED_SNAPSHOT,
        "catalogue",
        "snap",
        "folder",
    )
    script = replace(
        SCRIPT,
        nodes=(NODES[0], trigger, d.SetIni("ini", "Edit", target=target, section="x", key="y")),
    )
    assert find_local_problems(script) == ()
    assert any(
        i.code == "incompatible_trigger"
        for i in find_local_problems(replace(script, nodes=(NODES[0], NODES[1], script.nodes[2])))
    )


def test_deleted_snapshot_cannot_be_used_for_event_backup():
    trigger = replace(NODES[1], event=d.EventType.SNAPSHOT_DELETED)
    script = replace(SCRIPT, nodes=(trigger, NODES[-1]))
    assert find_local_problems(script)[0].code == "incompatible_trigger"


@pytest.mark.parametrize(
    "data",
    [b"{}", b"\xff", b'{"schema_version": 9}', b'{"schema_version":1,"schema_version":1}', b"NaN"],
)
def test_rejects_bad_json(data):
    with pytest.raises(ValueError):
        deserialize_resource(data)


def test_unknown_node_and_extra_field_rejected():
    raw = json.loads(serialize_resource(SCRIPT))
    raw["data"]["nodes"][0]["type"] = "future"
    with pytest.raises(ValueError):
        deserialize_resource(json.dumps(raw).encode())
    raw = json.loads(serialize_resource(VAR))
    raw["data"]["extra"] = True
    with pytest.raises(ValueError):
        deserialize_resource(json.dumps(raw).encode())


@pytest.mark.parametrize(
    "names",
    [
        ("File.json", "file.JSON"),
        ("caf\u00e9.json", "cafe\u0301.json"),
        ("CON.json",),
        ("../x.json",),
        ("foo.",),
    ],
)
def test_cross_platform_filename_collisions(names):
    with pytest.raises(ValueError):
        validate_filenames(names)


def test_context_duplication_deletion_and_installation():
    source = d.SnapshotContext("old", "Original", ("tag",))
    result = d.SnapshotContext("new", "Copy", ("tag",))
    validate_event_context(d.EventContext(d.EventType.SNAPSHOT_DUPLICATED, "cat", result, source))
    validate_event_context(d.EventContext(d.EventType.SNAPSHOT_DELETED, "cat", source))
    validate_event_context(
        d.EventContext(
            d.EventType.SNAPSHOT_INSTALLED,
            "cat",
            result,
            associations=(d.Association("folder", "/actual"),),
        )
    )
    with pytest.raises(ValueError):
        validate_event_context(d.EventContext(d.EventType.SNAPSHOT_DUPLICATED, "cat", result))


def test_structure_rejects_repeated_ids():
    with pytest.raises(ValueError):
        validate_structure(replace(SCRIPT, nodes=(NODES[0], NODES[0])))


def test_null_variable_value_is_invalid_and_exchange_requires_value():
    raw = json.loads(serialize_resource(VAR))
    raw["data"]["value"] = None
    with pytest.raises(ValueError):
        deserialize_resource(json.dumps(raw).encode())
    assert find_local_problems(d.Exchange(d.shared_variable(VAR)))[0].code == "missing_value"


def test_local_catalogue_and_snapshot_resolution():
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "x",
        d.AssociationSource.CONFIGURED_SNAPSHOT,
        "cat",
        "snap",
        "folder",
    )
    script = replace(
        SCRIPT, nodes=(NODES[0], d.SetIni("edit", "Edit", target=target, section="s", key="k"))
    )
    assert find_local_problems(script, available_catalogues={})[0].code == "missing_catalogue"
    assert (
        find_local_problems(script, available_catalogues={"cat": set()})[0].code
        == "missing_snapshot"
    )
    assert not find_local_problems(script, available_catalogues={"cat": {"snap"}})


def test_event_context_for_all_events():
    snapshot = d.SnapshotContext("snap", "Snapshot")
    for event in d.EventType:
        if event is d.EventType.SNAPSHOT_DUPLICATED:
            context = d.EventContext(event, "cat", snapshot, d.SnapshotContext("source", "Source"))
        elif event is d.EventType.BACKUP_DELETED:
            context = d.EventContext(
                event, "cat", backup_id="backup", associated_snapshot_id="snap"
            )
        else:
            context = d.EventContext(event, "cat", snapshot)
        validate_event_context(context)


def test_event_capabilities_cover_every_event():
    assert set(d.EVENT_CAPABILITIES) == set(d.EventType)
    assert d.EVENT_CAPABILITIES[d.EventType.SNAPSHOT_DUPLICATED].duplication_source
    assert d.EVENT_CAPABILITIES[d.EventType.SNAPSHOT_DELETED].pre_deletion_snapshot
    assert d.EVENT_CAPABILITIES[d.EventType.SNAPSHOT_INSTALLED].installation_associations


def test_checked_in_examples_round_trip():
    from pathlib import Path

    examples = Path(__file__).parent / "fixtures" / "script_definitions"
    files = sorted(examples.glob("*.json"))
    assert len(files) == 7
    for path in files:
        data = path.read_bytes()
        assert serialize_resource(deserialize_resource(data)) == data


def test_local_validation_rejects_missing_nodes_and_shell():
    script = replace(SCRIPT, nodes=())
    assert {issue.code for issue in find_local_problems(script)} == {
        "missing_trigger",
        "missing_action",
    }
    assert any(
        issue.code == "shell_unavailable"
        for issue in find_local_problems(CMD, variables=(VAR,), available_shells=set())
    )


def test_invalid_local_dependency_is_not_accepted():
    bad = replace(VAR, type=d.VariableType.NUMBER, value="not a number")
    with pytest.raises(ValueError):
        find_local_problems(SCRIPT, commands=(CMD,), variables=(bad,))


def test_previous_versions_are_valid_only_for_local_folder_backups():
    action = d.CreateBackup(
        "backup",
        "Backup",
        source=d.TargetSource.EVENT,
        include_previous_versions=True,
    )
    script = replace(SCRIPT, nodes=(d.ManualTrigger("play", "Play"), action))

    with pytest.raises(ValueError, match="local folder backup"):
        validate_structure(script)

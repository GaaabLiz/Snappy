from types import SimpleNamespace

from snappy.controller import client_paths as client_paths_module


class _FakeDashboard:
    def __init__(self, catalogue):
        self.snap_catalogue = catalogue
        self.operations = []

    def run_heavy_operation(
        self,
        title,
        description,
        operation,
        *,
        on_result=None,
        **kwargs,
    ):
        self.operations.append((title, description, kwargs))
        result = operation()
        if on_result is not None:
            on_result(result)
        return True


def _snapshot():
    return SimpleNamespace(
        id="snap-1",
        name="Example",
        directories=[
            SimpleNamespace(folder_id="folder-1", original_path="/creator/one"),
            SimpleNamespace(folder_id="folder-2", original_path="/creator/two"),
        ],
    )


def test_complete_client_mapping_is_reused_without_opening_dialog(monkeypatch, tmp_path):
    paths = {"folder-1": tmp_path / "one", "folder-2": tmp_path / "two"}
    catalogue = SimpleNamespace(
        settings=SimpleNamespace(client_state_directory=tmp_path / "state"),
        get_client_paths=lambda _snapshot_id: paths,
        set_client_paths=lambda *_: (_ for _ in ()).throw(AssertionError("unexpected write")),
    )
    dashboard = _FakeDashboard(catalogue)
    shown = []
    monkeypatch.setattr(
        client_paths_module,
        "ClientPathsDialog",
        lambda *_args, **_kwargs: shown.append(True),
    )
    completed = []

    client_paths_module.ensure_client_paths(dashboard, object(), _snapshot(), completed.append)

    assert completed == [paths]
    assert shown == []
    assert len(dashboard.operations) == 1
    assert dashboard.operations[0][0] == "Check local folder mapping"


def test_missing_paths_are_saved_before_callback(monkeypatch, tmp_path):
    partial = {"folder-1": tmp_path / "one"}
    selected = {"folder-1": tmp_path / "one", "folder-2": tmp_path / "two"}
    saved = []
    catalogue = SimpleNamespace(
        settings=SimpleNamespace(client_state_directory=tmp_path / "state"),
        get_client_paths=lambda _snapshot_id: partial,
        set_client_paths=lambda snapshot_id, paths: saved.append((snapshot_id, paths)),
    )
    dashboard = _FakeDashboard(catalogue)
    events = []

    class _Dialog:
        def __init__(self, snapshot, existing, parent):
            events.append(("dialog", snapshot.id, existing, parent))
            self.paths = selected

        def exec(self):
            return True

    monkeypatch.setattr(client_paths_module, "ClientPathsDialog", _Dialog)
    completed = []

    client_paths_module.ensure_client_paths(dashboard, "parent", _snapshot(), completed.append)

    assert events == [("dialog", "snap-1", partial, "parent")]
    assert saved == [("snap-1", selected)]
    assert completed == [selected]
    assert [operation[0] for operation in dashboard.operations] == [
        "Check local folder mapping",
        "Save local folder mapping",
    ]
    assert all(operation[2]["update_dashboard"] is False for operation in dashboard.operations)


def test_cancelled_mapping_does_not_run_the_requested_action(monkeypatch, tmp_path):
    catalogue = SimpleNamespace(
        settings=SimpleNamespace(client_state_directory=tmp_path / "state"),
        get_client_paths=lambda _snapshot_id: {},
        set_client_paths=lambda *_: (_ for _ in ()).throw(AssertionError("unexpected write")),
    )
    dashboard = _FakeDashboard(catalogue)

    class _Dialog:
        paths = {}

        def __init__(self, *_args, **_kwargs):
            pass

        def exec(self):
            return False

    monkeypatch.setattr(client_paths_module, "ClientPathsDialog", _Dialog)
    completed = []

    client_paths_module.ensure_client_paths(dashboard, object(), _snapshot(), completed.append)

    assert completed == []
    assert len(dashboard.operations) == 1


def test_opening_associated_folder_uses_the_current_client_mapping(monkeypatch, tmp_path):
    from snappy.controller import catalogue as catalogue_controller_module

    controller = catalogue_controller_module.CatalogueController.__new__(
        catalogue_controller_module.CatalogueController
    )
    controller.dash_model = object()
    controller.view = object()
    opened = []
    controller._CatalogueController__open_directory = opened.append
    snapshot = _snapshot()
    mapped_folder = tmp_path / "mapped-folder"

    monkeypatch.setattr(
        catalogue_controller_module,
        "ensure_client_paths",
        lambda _dashboard, _parent, _snapshot, callback: callback({"folder-1": mapped_folder}),
    )

    controller._CatalogueController__open_associated_folder(snapshot, "folder-1")

    assert opened == [mapped_folder]

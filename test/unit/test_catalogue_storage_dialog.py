from PySide6.QtWidgets import QDialog
from snappy.view.catalogue.catalogue.associations import paths as client_paths_dialog

from snappy.core.snap import SnapDirAssociation, Snapshot
from snappy.view.catalogue.associations.paths import ClientPathsDialog
from snappy.view.settings.catalogue import CatalogueStorageDialog


def test_catalogue_storage_dialog_switches_between_local_and_remote(qtbot, tmp_path):
    dialog = CatalogueStorageDialog(str(tmp_path), False)
    qtbot.addWidget(dialog)

    assert dialog.is_remote is False
    dialog.storage_type.setCurrentIndex(1)
    assert dialog.is_remote is True
    dialog.storage_type.setCurrentIndex(0)
    assert dialog.is_remote is False
    assert dialog.catalogue_path == str(tmp_path)


def test_client_paths_dialog_requires_absolute_mapping_for_every_folder(
    qtbot, monkeypatch, tmp_path
):
    snapshot = Snapshot(
        "snap",
        "Example",
        "",
        directories=[
            SnapDirAssociation(0, "/creator/one", "one"),
            SnapDirAssociation(1, "/creator/two", "two"),
        ],
    )
    warnings = []
    monkeypatch.setattr(
        client_paths_dialog,
        "show_message",
        lambda *args: warnings.append(args[2]),
    )
    dialog = ClientPathsDialog(snapshot, {"one": tmp_path / "one"})
    qtbot.addWidget(dialog)

    dialog.accept()

    assert dialog.result() != QDialog.DialogCode.Accepted
    assert warnings
    dialog._edits["two"].setText(str(tmp_path / "two"))
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.paths == {"one": tmp_path / "one", "two": tmp_path / "two"}

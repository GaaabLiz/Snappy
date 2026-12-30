from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from snappy.application.i18n import tr
from snappy.core.scripts.recovery.publication import ExecutionPublications
from snappy.core.scripts.recovery.tree_versions import (
    delete_catalogue_retained_original,
)
from snappy.view.catalogue.dialogs import RetainedOriginalsDialog
from snappy.view.util.confirmation import ConfirmationSection

if TYPE_CHECKING:
    from snappy.controller.catalogue import CatalogueController


@dataclass
class RecoveryController:
    catalogue: "CatalogueController"

    def manage_retained_originals(self):
        """Load preserved PylizLib originals away from the GUI thread."""

        def show_dialog(records):
            dialog = RetainedOriginalsDialog(records, self.catalogue.view)
            dialog.signal_open_requested.connect(self._open_retained_original)
            dialog.signal_delete_requested.connect(partial(self._delete_retained_original, dialog))
            dialog.signal_forget_requested.connect(
                partial(self._forget_retained_original_reference, dialog)
            )
            dialog.signal_refresh_requested.connect(
                partial(self._refresh_retained_originals, dialog)
            )
            dialog.exec()

        self.catalogue.dash_model.run_heavy_operation(
            tr("Retained original copies"),
            tr("Loading retained copies..."),
            self.catalogue.dash_model.snap_catalogue.inspect_retained_originals,
            update_dashboard=False,
            error_msg_title=tr("Could not read retained copies"),
            on_result=show_dialog,
        )

    def _open_retained_original(self, record):
        """Open the containing directory of one selected preserved copy."""
        self.catalogue.open_directory(record.retained_path.parent)

    def _delete_retained_original(self, dialog, record):
        """Confirm and remove one selected copy, then refresh the open dialog."""
        retained_path = record.retained_path
        if not self.catalogue.confirm(
            self.catalogue.view,
            tr("Delete retained copy"),
            tr("Deleting this retained copy cannot be undone. Continue?"),
            tr("Delete retained copy"),
            [
                ConfirmationSection(
                    tr("Retained copy path:"),
                    [retained_path],
                ),
                ConfirmationSection(tr("Current destination:"), [record.original_path]),
            ],
        ):
            return

        catalogue = self.catalogue.dash_model.snap_catalogue

        locks = self.catalogue.retained_tree_locks

        def delete_and_refresh():
            if locks is None:
                catalogue.delete_retained_original(record.record_id)
            else:
                history = self.catalogue.script_history
                delete_catalogue_retained_original(
                    catalogue,
                    record.record_id,
                    locks=locks,
                    **({"publications": ExecutionPublications(history)} if history else {}),
                )
            return catalogue.inspect_retained_originals()

        self.catalogue.dash_model.run_heavy_operation(
            tr("Delete retained copy"),
            tr("Deleting retained copy..."),
            delete_and_refresh,
            success_msg_title=tr("Retained copy deleted."),
            success_msg=tr("Retained copy deleted."),
            update_dashboard=False,
            error_msg_title=tr("Could not delete retained copy"),
            error_msg_template=tr("The retained copy was kept. Error: {error}"),
            on_result=dialog.set_records,
        )

    def _forget_retained_original_reference(self, dialog, record):
        """Remove one stale registry reference without changing any files on disk."""
        if not self.catalogue.confirm(
            self.catalogue.view,
            tr("Remove registry reference"),
            tr("Removing this reference leaves files untouched. Continue?"),
            tr("Remove registry reference"),
            [
                ConfirmationSection(tr("Retained copy path:"), [record.retained_path]),
                ConfirmationSection(tr("Current destination:"), [record.original_path]),
            ],
        ):
            return

        catalogue = self.catalogue.dash_model.snap_catalogue

        def forget_and_refresh():
            catalogue.forget_retained_original_reference(record.record_id)
            return catalogue.inspect_retained_originals()

        self.catalogue.dash_model.run_heavy_operation(
            tr("Remove registry reference"),
            tr("Removing registry reference..."),
            forget_and_refresh,
            success_msg_title=tr("Registry reference removed."),
            success_msg=tr("Registry reference removed. The files on disk were left unchanged."),
            update_dashboard=False,
            error_msg_title=tr("Could not remove registry reference"),
            error_msg_template=tr("The registry reference was kept. Error: {error}"),
            on_result=dialog.set_records,
        )

    def _refresh_retained_originals(self, dialog):
        """Recheck retained-copy identities after a drive or permission change."""
        self.catalogue.dash_model.run_heavy_operation(
            tr("Retained original copies"),
            tr("Refreshing retained-copy status..."),
            self.catalogue.dash_model.snap_catalogue.inspect_retained_originals,
            update_dashboard=False,
            error_msg_title=tr("Could not read retained copies"),
            on_result=dialog.set_records,
        )

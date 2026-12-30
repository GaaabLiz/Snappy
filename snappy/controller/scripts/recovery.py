"""Review previous versions and interrupted script publications."""

from threading import Event
from types import SimpleNamespace

from pylizlib.core.os.paths.safety import assert_no_link_components
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QProgressDialog

from snappy.application.i18n import tr
from snappy.core.scripts.actions.local_copy import restore_retained_tree_version
from snappy.core.scripts.recovery.publication import ExecutionPublications
from snappy.core.scripts.recovery.tree_publication import (
    pending_tree_publications,
    recover_tree_publication,
    recover_tree_publications,
)
from snappy.core.scripts.recovery.tree_versions import (
    RetainedTreeSizeCancelled,
    delete_retained_tree_version,
    measure_retained_tree_version_size,
    remove_retained_tree_version_reference,
    retained_tree_version,
    retained_tree_versions,
)
from snappy.view.common.dialogs import (
    choose_detailed_item,
    choose_item,
    choose_three,
    confirm,
    show_message,
)


class RecoveryController:
    def __init__(self, history, service, view, *, submit, refresh, show_error):
        self.history = history
        self.service = service
        self.view = view
        self.submit = submit
        self.refresh = refresh
        self.show_error = show_error

    def review(self, run_id):
        def show(records):
            parent = self.view.history_dialog
            if parent is None:
                return
            pending = [record for record in records if record.state != "resolved"]
            if not pending:
                show_message(parent, tr("Recovery copies"), tr("No recovery copies need review."))
                return
            labels = [f"{record.path} — {record.node_id}" for record in pending]
            selected = choose_item(parent, tr("Recovery copies"), labels)
            if selected is None:
                return
            record = pending[labels.index(selected)]
            outcome = {
                "published": tr("Replacement published"),
                "not_published": tr("Replacement not published"),
                "uncertain": tr("Replacement outcome uncertain"),
            }[record.state]
            choice = choose_three(
                parent,
                tr("Recovery copies"),
                f"{outcome}\n{record.path}\n{record.recovery_path}\n\n"
                + tr("Marking this record as reviewed allows normal cleanup to resume."),
                tr("Open recovery folder"),
                tr("Mark as reviewed"),
            )
            if choice == 1:
                path = record.recovery_path
                try:
                    assert_no_link_components(path)
                    if not path.is_file():
                        raise FileNotFoundError(path)
                    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent))):
                        raise OSError("Could not open recovery folder")
                except (OSError, ValueError):
                    show_message(parent, tr("Recovery copies"), tr("Recovery copy is unavailable."))
            elif choice == 2:
                self.submit(
                    lambda: ExecutionPublications(self.history).acknowledge(run_id, record.node_id),
                    lambda _: self.refresh(),
                )

        self.submit(lambda: ExecutionPublications(self.history).records(run_id), show)

    def review_trees(self):
        def load():
            return (
                pending_tree_publications(self.history.locks),
                retained_tree_versions(self.history.locks),
            )

        def show(result):
            records, versions = result
            items = []
            for record in records:
                destination = ", ".join(str(entry.destination) for entry in record.entries)
                scope = destination or record.stage or record.journal
                items.append(("publication", record, f"{scope} — {record.journal.name}"))
            for version in versions:
                destination = (
                    str(version.destination)
                    if version.destination is not None
                    else tr("Unavailable")
                )
                size = (
                    f"{tr('Recorded size:')} {version.size_bytes} bytes"
                    if version.size_bytes is not None
                    else tr("Unavailable")
                )
                version_label = (
                    tr("Rollback copy") if version.role == "rollback" else tr("Previous version")
                )
                items.append(
                    (
                        "retained",
                        version,
                        f"{version_label} — {destination} — {size} — {version.id[:8]}",
                    )
                )
            if not items:
                show_message(
                    self.view,
                    tr("Recovery copies"),
                    tr("No recovery copies need review."),
                )
                return
            selected = choose_item(
                self.view, tr("Recovery copies"), [label for _, _, label in items]
            )
            if selected is None:
                return
            kind, record, _ = items[[label for _, _, label in items].index(selected)]
            if kind == "retained":
                version = record
                rollback_copy = version.role == "rollback"
                size = (
                    str(version.size_bytes) if version.size_bytes is not None else tr("Unavailable")
                )
                path_label = (
                    tr("Retained copy path:") if rollback_copy else tr("Previous version path:")
                )
                details = (
                    f"{tr('Current destination:')} {version.destination or tr('Unavailable')}\n"
                    f"{path_label} {version.recovery_path or tr('Unavailable')}\n"
                    f"{tr('Created:')} {version.created_at or tr('Unavailable')}\n"
                    f"{tr('Recorded size:')} "
                    f"{size} bytes\n"
                    f"{tr('Recovery state:')} "
                    f"{tr('Ready') if version.status == 'valid' else tr('Damaged')}"
                )
                if version.problem:
                    details += f"\n{tr('Problem:')} {version.problem}"
                if version.status != "valid":
                    verify_label = tr("Verify retained copy again")
                    remove_reference_label = tr("Remove registry reference")
                    choices = (
                        (verify_label, remove_reference_label) if version.id != "unknown" else ()
                    )
                    choice = (
                        choose_detailed_item(
                            self.view,
                            tr("Recovery copies"),
                            details,
                            choices,
                        )
                        if choices
                        else None
                    )
                    if not choices:
                        show_message(self.view, tr("Recovery copies"), details)
                    elif choice == verify_label:

                        def verify_again():
                            return retained_tree_version(self.history.locks, version.id)

                        def show_verification(updated):
                            state = tr("Ready") if updated.status == "valid" else tr("Damaged")
                            result = (
                                f"{tr('Verification result:')} {state}\n"
                                f"{updated.recovery_path or tr('Unavailable')}"
                            )
                            if updated.problem:
                                result += f"\n{tr('Problem:')} {updated.problem}"
                            show_message(self.view, tr("Recovery copies"), result)

                        self.submit(verify_again, show_verification)
                    elif choice == remove_reference_label:
                        if confirm(
                            self.view,
                            tr("Recovery copies"),
                            tr("Removing this reference leaves files untouched. Continue?"),
                        ):
                            self.submit(
                                lambda: remove_retained_tree_version_reference(
                                    self.history.locks, version.id
                                ),
                                lambda _: show_message(
                                    self.view,
                                    tr("Recovery copies"),
                                    tr(
                                        "Registry reference removed. "
                                        "The files on disk were left unchanged."
                                    ),
                                ),
                            )
                    return
                if (
                    not rollback_copy and version.destination is None
                ) or version.recovery_path is None:
                    show_message(self.view, tr("Recovery copies"), details)
                    return
                open_label = (
                    tr("Open retained copy folder")
                    if rollback_copy
                    else tr("Open previous version folder")
                )
                measure_label = tr("Calculate current size")
                delete_label = (
                    tr("Delete retained copy") if rollback_copy else tr("Delete previous version")
                )
                choices = [open_label, measure_label]
                if not rollback_copy:
                    choices.append(tr("Restore previous version"))
                choices.append(delete_label)
                choice = choose_detailed_item(
                    self.view,
                    tr("Recovery copies"),
                    details,
                    tuple(choices),
                )
                if choice == open_label:
                    try:
                        path = version.recovery_path
                        assert_no_link_components(path)
                        folder = path if path.is_dir() else path.parent
                        if not folder.is_dir() or not QDesktopServices.openUrl(
                            QUrl.fromLocalFile(str(folder))
                        ):
                            raise OSError("Could not open previous version folder")
                    except (OSError, ValueError):
                        show_message(
                            self.view,
                            tr("Recovery copies"),
                            tr("Recovery copy is unavailable."),
                        )
                elif choice == measure_label:
                    cancelled = Event()
                    scanned_entries = [0]
                    progress = QProgressDialog(
                        tr("Scanning retained copy..."),
                        tr("Cancel"),
                        0,
                        0,
                        self.view,
                    )
                    progress.setWindowModality(Qt.WindowModality.WindowModal)
                    progress.setMinimumDuration(0)
                    progress.canceled.connect(cancelled.set)
                    timer = QTimer(progress)
                    timer.setInterval(100)
                    timer.timeout.connect(
                        lambda: progress.setLabelText(
                            tr("Scanned {count} entries").format(count=scanned_entries[0])
                        )
                    )
                    timer.start()
                    progress.show()

                    def measure_size():
                        return measure_retained_tree_version_size(
                            self.history.locks,
                            version.id,
                            is_cancelled=cancelled.is_set,
                            on_entry=lambda: scanned_entries.__setitem__(0, scanned_entries[0] + 1),
                        )

                    def show_measured_size(size):
                        show_message(
                            self.view,
                            tr("Recovery copies"),
                            f"{tr('Measured size:')} {size} bytes",
                        )

                    def close_progress():
                        timer.stop()
                        progress.close()

                    def show_measure_error(error):
                        if not isinstance(error, RetainedTreeSizeCancelled):
                            self.show_error(error)

                    self.submit(
                        measure_size,
                        show_measured_size,
                        finally_call=close_progress,
                        on_error=show_measure_error,
                    )
                elif not rollback_copy and choice == tr("Restore previous version"):

                    def restore():
                        return restore_retained_tree_version(
                            version.id,
                            SimpleNamespace(is_cancelled=False),
                            protected=(
                                *getattr(self.service, "protected", ()),
                                *getattr(self.service, "storage_paths", ()),
                            ),
                            locks=self.history.locks,
                            publications=ExecutionPublications(self.history),
                        )

                    self.submit(
                        restore,
                        lambda result: show_message(
                            self.view,
                            tr("Recovery copies"),
                            result.recovery_warning or tr("Previous version restored."),
                        ),
                    )
                elif choice == delete_label and confirm(
                    self.view,
                    tr("Recovery copies"),
                    tr(
                        "Deleting this retained copy cannot be undone. Continue?"
                        if rollback_copy
                        else "Deleting this previous version cannot be undone. Continue?"
                    ),
                ):
                    self.submit(
                        lambda: delete_retained_tree_version(
                            self.history.locks,
                            version.id,
                            publications=ExecutionPublications(self.history),
                        ),
                        lambda _: show_message(
                            self.view,
                            tr("Recovery copies"),
                            tr(
                                "Retained copy deleted."
                                if rollback_copy
                                else "Previous version deleted."
                            ),
                        ),
                    )
                return

            recovery_folder = record.stage if record.stage is not None else tr("Unavailable")
            status = {
                "valid": tr("Ready"),
                "conflict": tr("Conflict"),
                "damaged": tr("Damaged"),
                "cleanup_pending": tr("Cleanup pending"),
                "registration_pending": tr("Registration pending"),
            }.get(record.status, tr("Unavailable"))
            details = [
                f"{record.kind.title()} publication\nJournal: {record.journal}\n"
                f"Recovery folder: {recovery_folder}\n{tr('Recovery state:')} {status}"
            ]
            if record.problem:
                details.append(f"{tr('Problem:')} {record.problem}")
            for entry in record.entries:
                details.extend(
                    (
                        f"\nDestination: {entry.destination}",
                        f"Original: {entry.recovery_path}",
                        f"Replacement: {entry.replacement_path}",
                    )
                )
            choice = choose_detailed_item(
                self.view,
                tr("Recovery copies"),
                "\n".join(details),
                (
                    tr("Open recovery folder"),
                    tr("Retry this publication"),
                    tr("Retry all publications"),
                ),
            )
            if choice == tr("Open recovery folder"):
                try:
                    if record.stage is None or not record.stage.is_dir():
                        raise FileNotFoundError(record.stage)
                    assert_no_link_components(record.stage)
                    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(record.stage))):
                        raise OSError("Could not open recovery folder")
                except (OSError, ValueError):
                    show_message(
                        self.view,
                        tr("Recovery copies"),
                        tr("Recovery copy is unavailable."),
                    )
            elif choice == tr("Retry this publication"):

                def retry():
                    unresolved = recover_tree_publication(self.history.locks, record.journal)
                    if unresolved:
                        raise OSError(
                            "Tree publication recovery still needs attention: "
                            + ", ".join(unresolved)
                        )
                    return tr("Selected recovery completed.")

                self.submit(
                    retry,
                    lambda message: show_message(
                        self.view,
                        tr("Recovery copies"),
                        message,
                    ),
                )
            elif choice == tr("Retry all publications"):

                def retry_all():
                    pending = pending_tree_publications(self.history.locks)
                    unresolved = set(recover_tree_publications(self.history.locks))
                    results = []
                    for item in pending:
                        state = (
                            tr("Recovery still needs attention")
                            if str(item.journal) in unresolved
                            else tr("Recovery completed")
                        )
                        results.append(f"{item.journal}: {state}")
                    known = {str(item.journal) for item in pending}
                    results.extend(
                        f"{path}: {tr('Recovery still needs attention')}"
                        for path in unresolved
                        if path not in known
                    )
                    return "\n".join(results) or tr("No recovery copies need review.")

                self.submit(
                    retry_all,
                    lambda message: show_message(
                        self.view,
                        tr("Recovery copies"),
                        message,
                    ),
                )

        self.submit(load, show)

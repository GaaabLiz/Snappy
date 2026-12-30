"""Route prepared actions and record their results."""

from dataclasses import replace
from io import StringIO
from time import monotonic

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions.archives import ZipExtractionResult, run_zip_extraction
from snappy.core.scripts.actions.file_target import resolve_file_target
from snappy.core.scripts.actions.files import (
    FileActionCancelled,
    FileActionHandler,
    FileActionResult,
)
from snappy.core.scripts.actions.local_copy import (
    LocalBackupResult,
    LocalReplacementResult,
    run_local_backup,
    run_local_replacement,
)
from snappy.core.scripts.actions.shell import ShellActionHandler
from snappy.core.scripts.catalogue.access import (
    CatalogueActionCancelled,
    run_catalogue_action,
)
from snappy.core.scripts.catalogue.associations import run_associated_action
from snappy.core.scripts.catalogue.backup import (
    CatalogueBackupHandler,
    ScriptBackupResult,
)
from snappy.core.scripts.execution.contracts import (
    CommandCancelled,
    CommandError,
    CommandResult,
)
from snappy.core.scripts.execution.output import (
    FileBackedText,
    command_output_encoding,
)
from snappy.core.scripts.execution.resolution import resolve_action
from snappy.core.scripts.recovery.deferred import DeferredPublication
from snappy.core.scripts.recovery.publication import ExecutionPublications


class ActionDispatcher:
    """Execute one run's worker actions and retain outputs across its segments."""

    def __init__(
        self,
        prepared,
        directory,
        lease,
        capture,
        *,
        executor,
        observer,
        history,
        logs,
        protected,
        catalogue,
        confirmed_targets,
        resolve_catalogue,
        verify_event_snapshot,
        association_scope,
    ):
        self.prepared = prepared
        self.run_id = prepared.execution.id
        self.directory = directory
        self.lease = lease
        self.capture = capture
        self.observer = observer
        self.history = history
        self.logs = logs
        self.protected = protected
        self.catalogue = catalogue
        self.confirmed_targets = confirmed_targets
        self.resolve_catalogue = resolve_catalogue
        self.verify_event_snapshot = verify_event_snapshot
        self.association_scope = association_scope
        self.actions = [
            node
            for node in prepared.execution.script.nodes
            if isinstance(node, (d.Action, d.InputNode))
        ]
        self.values = {}
        self.linked_command_outputs = {
            part.node_id
            for binding in prepared.execution.script.field_bindings
            for part in binding.parts
            if isinstance(part, d.OutputReference) and part.output == "output"
        }
        self._previews: dict[str, StringIO] = {}
        self._next_write: dict[str, float] = {}
        self.outputs = {node.id: "" for node in self.actions}
        self.details = {node.id: "" for node in self.actions}
        self.truncated = {node.id: False for node in self.actions}
        self.indices = {node.id: index for index, node in enumerate(self.actions)}

        self.handler = ShellActionHandler(
            prepared, directory.path, output=self.emit_output, runner=executor
        )

    def emit_output(self, node_id, text):
        self.observer.output(self.run_id, node_id, text)
        if node_id not in self._previews:
            self._previews[node_id] = StringIO()
        preview = self._previews[node_id]
        remaining = 65536 - preview.tell()
        self.truncated[node_id] |= len(text) > remaining
        if not remaining or not text:
            return
        preview.write(text[:remaining])
        now = monotonic()
        if now < self._next_write.get(node_id, 0) and preview.tell() < 65536:
            return
        self._next_write[node_id] = now + 0.5
        self.outputs[node_id] = preview.getvalue()
        node = self.actions[self.indices[node_id]]
        self.lease.update_action(
            d.ActionResult(node.id, node.name, d.ActionStatus.RUNNING, output=self.outputs[node.id])
        )

    def __call__(self, action, task):
        def check_stop():
            if task.is_cancelled:
                raise FileActionCancelled("Script action cancelled")

        self.lease.update_action(
            d.ActionResult(
                action.id, action.name, d.ActionStatus.RUNNING, output=self.outputs[action.id]
            )
        )
        self.handler.on_terminal = lambda session: self.observer.terminal_requested(
            self.run_id, action.id, session
        )
        try:
            action, snapshot_value = resolve_action(
                self.prepared.execution.script, action, self.values, check_stop=check_stop
            )
            value = self.dispatch(action, task, snapshot_value)
        except (CommandCancelled, FileActionCancelled, CatalogueActionCancelled):
            self.lease.update_action(
                d.ActionResult(
                    action.id,
                    action.name,
                    d.ActionStatus.CANCELLED,
                    output=self.outputs[action.id],
                )
            )
            raise
        except Exception as failure:
            self.details[action.id] = str(failure)
            if isinstance(failure, CommandError) and failure.code is not None:
                self.details[action.id] += f" Exit code: {failure.code}"
            self.lease.update_action(
                d.ActionResult(
                    action.id,
                    action.name,
                    d.ActionStatus.FAILED,
                    detail=self.details[action.id],
                    output=self.outputs[action.id],
                )
            )
            raise
        if isinstance(value, CommandResult):
            self.details[action.id] = f"Exit code: {value.exit_code}"
        elif isinstance(value, ZipExtractionResult):
            self.values[d.OutputReference(action.id, "directory")] = str(value.directory)
            self.details[action.id] = f"Extracted to: {value.directory}"
            if value.recovery_path:
                self.details[action.id] += f"; previous versions: {value.recovery_path}"
            if value.recovery_warning:
                self.details[action.id] += f"; {value.recovery_warning}"
        elif isinstance(value, LocalReplacementResult):
            self.details[action.id] = f"Copied to: {value.path}"
            if value.recovery_path:
                self.details[action.id] += f"; previous version: {value.recovery_path}"
            if value.recovery_warning:
                self.details[action.id] += f"; {value.recovery_warning}"
        elif isinstance(value, LocalBackupResult) and value.archive is None:
            self.details[action.id] = (
                f"Backup skipped because the folder does not exist: {value.source}"
            )
        elif isinstance(value, (ScriptBackupResult, LocalBackupResult)):
            self.values[d.OutputReference(action.id, "archive")] = str(value.archive)
            self.details[action.id] = f"Backup archive: {value.archive}"
        elif isinstance(value, FileActionResult):
            self.values[d.OutputReference(action.id, "path")] = str(value.path)
            self.values[d.OutputReference(action.id, "changed")] = value.changed
            self.details[action.id] = f"File: {value.path}"
            if value.recovery_path:
                self.details[action.id] += f"; recovery copy: {value.recovery_path}"
            elif not value.changed:
                self.details[action.id] += "; unchanged"
        if self.truncated[action.id]:
            self.details[action.id] += " (output preview truncated; see logs)"
        status = (
            d.ActionStatus.CANCELLED
            if task.is_cancelled
            and not isinstance(
                value,
                (
                    CommandResult,
                    FileActionResult,
                    ScriptBackupResult,
                    ZipExtractionResult,
                    LocalBackupResult,
                    LocalReplacementResult,
                ),
            )
            else d.ActionStatus.COMPLETED
        )
        self.lease.update_action(
            d.ActionResult(
                action.id,
                action.name,
                status,
                detail=self.details[action.id],
                output=self.outputs[action.id],
            )
        )
        return value

    def _command(self, action, task):
        output_reference = d.OutputReference(action.id, "output")
        code_reference = d.OutputReference(action.id, "exit_code")
        linked_output = action.id in self.linked_command_outputs
        linked_text = (
            FileBackedText(
                self.logs.paths(self.capture.identifier, self.indices[action.id])["stdout"],
                command_output_encoding(self.handler.commands[action.command_id]),
            )
            if linked_output
            else None
        )
        with self.capture.open_command(self.indices[action.id]) as stream:
            self.handler.stream_output = lambda node_id, name, data: stream(name, data)
            try:
                value = self.handler(action, task)
            except CommandError as failure:
                if failure.code is not None:
                    self.values[code_reference] = failure.code
                    if linked_text is not None:
                        self.values[output_reference] = linked_text
                raise
            finally:
                # The terminal action update must include the last partial interval.
                preview = self._previews.pop(action.id, None)
                if preview is not None:
                    self.outputs[action.id] = preview.getvalue()
                self._next_write.pop(action.id, None)
                self.handler.stream_output = None
        self.values[code_reference] = value.exit_code
        if linked_text is not None:
            self.values[output_reference] = linked_text
        return value

    def _archive(self, action, task):
        value = run_zip_extraction(
            action,
            self.directory.path,
            task,
            protected=self.protected(),
            locks=self.history.locks,
            publications=ExecutionPublications(self.history),
        )
        return value

    def _local_copy(self, action, task):
        operation_arguments = {
            "locks": self.history.locks,
            "protected": (
                *self.protected(),
                self.directory.path / ".snappy-execution",
            ),
        }
        if isinstance(action, d.ReplaceLocalEntry):
            value = run_local_replacement(
                action,
                task,
                publications=ExecutionPublications(self.history),
                **operation_arguments,
            )
        else:
            retained_original_entries = ()
            catalogue = self.catalogue
            if not action.include_previous_versions and catalogue is not None:
                retained_originals = run_catalogue_action(
                    catalogue,
                    catalogue.list_retained_originals,
                    is_cancelled=lambda: task.is_cancelled,
                    on_update=lambda update: self.observer.catalogue_update(
                        self.run_id, action.id, update
                    ),
                )
                retained_original_entries = tuple(
                    (record.retained_path, record.device, record.inode)
                    for record in retained_originals
                )
            value = run_local_backup(
                action,
                task,
                **operation_arguments,
                retained_original_entries=retained_original_entries,
                publications=ExecutionPublications(self.history),
            )
        return value

    def _backup(self, action, task, snapshot_value):
        if self.resolve_catalogue is None:
            raise ValueError("Catalogue service is unavailable")
        backup = CatalogueBackupHandler(
            self.resolve_catalogue,
            self.prepared.execution.context,
            verify_event_snapshot=self.verify_event_snapshot,
            retained_tree_locks=self.history.locks,
            on_update=lambda update: self.observer.catalogue_update(self.run_id, action.id, update),
        )
        value = (
            backup(action, task, snapshot_value=snapshot_value)
            if snapshot_value is not None
            else backup(action, task)
        )
        return value

    def _edit_file(self, action, task):
        target = action.target
        associated = target is not None and target.location is d.FileLocation.SNAPSHOT_FOLDER
        publication = (
            DeferredPublication(self.history, self.run_id, action.id)
            if associated
            else ExecutionPublications(self.history)
        )
        protected = self.protected()
        resolve_catalogue = self.resolve_catalogue
        if associated and resolve_catalogue is not None:
            catalogue_id = (
                target.catalogue_id
                if target.association_source is d.AssociationSource.CONFIGURED_SNAPSHOT
                else self.prepared.execution.context.catalogue_id
                if self.prepared.execution.context is not None
                else ""
            )
            selected_catalogue = resolve_catalogue(catalogue_id)
            if selected_catalogue is None:
                raise ValueError("The selected catalogue is unavailable")
            protected = (*protected, selected_catalogue.path_catalogue)
        association_scope = None
        resolve_association = self.association_scope
        if resolve_association is not None:

            def association_scope(item):
                return resolve_association(item, self.prepared.execution.context)

        file_handler = FileActionHandler(
            publication,
            self.run_id,
            self.directory.path,
            protected=protected,
            association_scope=association_scope,
            confirmed_targets=self.confirmed_targets,
        )
        try:
            if associated and resolve_catalogue is not None:

                def edit_associated(folder):
                    relative = d.FileTarget(d.FileLocation.WORKING_DIRECTORY, target.path)
                    with resolve_file_target(relative, folder) as path:
                        local = replace(
                            action,
                            target=d.FileTarget(d.FileLocation.LOCAL, str(path)),
                        )
                        return file_handler(local, task)

                def resolve_selected(identity):
                    current = resolve_catalogue(identity)
                    return current if current is selected_catalogue else None

                value = run_associated_action(
                    target,
                    self.prepared.execution.context,
                    resolve_selected,
                    edit_associated,
                    is_cancelled=lambda: task.is_cancelled,
                    verify_event_snapshot=self.verify_event_snapshot,
                    on_update=lambda update: self.observer.catalogue_update(
                        self.run_id, action.id, update
                    ),
                )
            else:
                value = file_handler(action, task)
        finally:
            if isinstance(publication, DeferredPublication):
                publication.flush()
        return value

    def dispatch(self, action, task, snapshot_value):
        if isinstance(action, d.RunCommand):
            return self._command(action, task)
        elif isinstance(action, d.ExtractZip):
            return self._archive(action, task)
        elif isinstance(action, d.ReplaceLocalEntry) or (
            isinstance(action, d.CreateBackup) and action.source is d.TargetSource.LOCAL_FOLDER
        ):
            return self._local_copy(action, task)
        elif isinstance(action, d.CreateBackup):
            return self._backup(action, task, snapshot_value)
        else:
            return self._edit_file(action, task)

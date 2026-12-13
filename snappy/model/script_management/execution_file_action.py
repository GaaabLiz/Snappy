"""Run one checked script file action using PylizLib publication."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pylizlib.core.os.filesystem.text_replacement import PublicationError, replace_text_files

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_file_rules import (
    MAX_REPLACEMENT_SIZE,
    transform_file_action,
)
from snappy.model.script_management.execution_file_target import resolve_file_target
from snappy.model.script_management.execution_publication import ExecutionPublications


class FileActionCancelled(ValueError):
    """Stop was observed before the file replacement was published."""


@dataclass(frozen=True)
class FileActionResult:
    """A completed file action and any retained original for manual recovery."""

    path: Path
    recovery_path: Path | None
    changed: bool


class FileActionHandler:
    """Resolve, transform and publish one action while keeping its access scope.

    The publication record is durable before the atomic exchange. The original
    remains beside the target, and a crash can be inspected without replaying
    the action. Snapshot targets require an injected coordinated scope.
    """

    def __init__(
        self,
        publications: ExecutionPublications,
        run_id: str,
        working_directory: Path,
        *,
        protected: tuple[Path, ...] = (),
        association_scope: Callable | None = None,
        confirmed_targets: dict | None = None,
    ):
        self.publications = publications
        self.run_id = run_id
        self.working_directory = working_directory
        self.protected = protected
        self.association_scope = association_scope
        self.confirmed_targets = dict(confirmed_targets or {})

    def __call__(self, action: d.Action, task) -> FileActionResult:
        if not isinstance(action, (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson)):
            raise ValueError("Unsupported file action")
        if action.target is None:
            raise ValueError("File target is required")
        self._stop_if_requested(task)
        with resolve_file_target(
            action.target, self.working_directory, association_scope=self.association_scope
        ) as path:
            recorded = False

            def transform(text):
                self._stop_if_requested(task)
                result = transform_file_action(action, text, path)
                self._stop_if_requested(task)
                return result

            def before(intent):
                nonlocal recorded
                self._stop_if_requested(task)
                try:
                    self.publications.begin(self.run_id, action.id, intent)
                except Exception as error:
                    raise ValueError("Could not record file publication") from error
                recorded = True
                self._stop_if_requested(task)

            try:
                changes = replace_text_files(
                    [path],
                    transform,
                    max_size=MAX_REPLACEMENT_SIZE,
                    recovery_prefix=".snappy-replacement-",
                    protected=self.protected,
                    before_publish=before,
                    confirmed_targets=(
                        [self.confirmed_targets[action.id]]
                        if action.id in self.confirmed_targets
                        else None
                    ),
                )
            except FileActionCancelled:
                if recorded:
                    self.publications.finish(self.run_id, action.id, "not_published")
                raise
            except PublicationError as error:
                if recorded:
                    self.publications.finish(
                        self.run_id, action.id, "published" if error.published else "uncertain"
                    )
                raise
            except Exception:
                if recorded:
                    self.publications.finish(self.run_id, action.id, "uncertain")
                raise
            if recorded:
                self.publications.finish(self.run_id, action.id, "published")
            return FileActionResult(
                path, changes[0].recovery_path if changes else None, bool(changes)
            )

    @staticmethod
    def _stop_if_requested(task) -> None:
        if task.is_cancelled:
            raise FileActionCancelled("File action was cancelled before publication")

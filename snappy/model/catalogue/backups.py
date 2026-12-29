"""Bind catalogue services to the current application profile."""

from snappy.application.i18n import tr
from snappy.core.catalogue.backups import BackupCommands
from snappy.model.history import log_action

_service = BackupCommands(
    tr=lambda *args, **kwargs: tr(*args, **kwargs),
    log_action=lambda category, action, details: log_action(category, action, details),
)
require_current_backup = _service.require_current_backup
plan_restore = _service.plan_restore
restore_backup = _service.restore_backup
delete_backup = _service.delete_backup
clear_managed_backups = _service.clear_managed_backups

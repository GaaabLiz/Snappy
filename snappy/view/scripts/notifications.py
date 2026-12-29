"""Present execution outcomes and history write failures."""

from pylizlib.qtfw.ui.notifications import notify
from qfluentwidgets import InfoBarIcon

from snappy.application.i18n import tr
from snappy.core.scripts import domain as d


def show_execution_result(
    parent, execution, history_error, *, notify_automatic_success, show_error
):
    if execution.status is d.ExecutionStatus.SUCCEEDED:
        icon, title, duration = InfoBarIcon.SUCCESS, tr("Script completed"), 6000
    elif execution.status is d.ExecutionStatus.CANCELLED:
        icon, title, duration = InfoBarIcon.INFORMATION, tr("Script cancelled"), 6000
    else:
        icon, title, duration = InfoBarIcon.ERROR, tr("Script completed with errors"), -1

    if history_error is not None:
        message = f"{execution.script.name} — {title}\n{history_error}"
        title = tr("Execution history could not be saved")
        if parent is None:
            show_error(f"{title}\n{message}")
        else:
            notify(parent, InfoBarIcon.WARNING, title, message, duration=-1)
        return

    if parent is None:
        return
    if (
        execution.status is d.ExecutionStatus.SUCCEEDED
        and execution.context is not None
        and not notify_automatic_success
    ):
        return
    notify(parent, icon, title, execution.script.name, duration=duration)

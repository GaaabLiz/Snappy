"""Capture transient event data under catalogue access and deliver it afterwards."""

import logging
from collections.abc import Callable

from snappy.model.history import defer_action_history
from snappy.model.script_management.catalogue_access import run_catalogue_action
from snappy.model.script_management.event_dispatch import perform_and_publish

logger = logging.getLogger(__name__)


def execute_catalogue_event(
    catalogue,
    operation: Callable,
    capture: Callable,
    publish: Callable,
    *,
    is_cancelled: Callable[[], bool],
    before: Callable | None = None,
    on_update=None,
    on_delivery_error=None,
):
    """Run a source operation and capture its event before releasing the gate.

    ``operation`` performs the source action and raises on failure. ``capture``
    receives its result and can read transient metadata while the same worker
    still owns the gate. For a deletion, ``before`` captures data before the
    operation and its result is passed as a second argument to ``capture``.
    Delivery happens only after release. Capture or delivery failures are
    reported separately from the successful source action.
    """

    def under_lock():
        try:
            captured_before = before() if before is not None else None
            capture_error = None
        except Exception as error:
            captured_before, capture_error = None, error
        result = operation()
        if capture_error is not None:
            return result, None, capture_error
        try:
            context = capture(result, captured_before) if before is not None else capture(result)
            return result, context, None
        except Exception as error:
            return result, None, error

    with defer_action_history():
        result, context, error = run_catalogue_action(
            catalogue,
            under_lock,
            is_cancelled=is_cancelled,
            on_update=on_update,
            translate_cancellation=False,
        )
    if error is not None:
        logger.error("Could not capture script event: %s", type(error).__name__)
        if on_delivery_error is not None:
            try:
                on_delivery_error(error)
            except Exception:
                logger.exception("Could not report script event capture failure")
        return result
    return perform_and_publish(
        lambda: (result, context), publish, on_delivery_error=on_delivery_error
    )

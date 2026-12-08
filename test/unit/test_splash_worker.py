from threading import get_ident
from types import SimpleNamespace

import pytest

from snappy.controller.splash import SplashController


def _controller_with_model(model):
    controller = object.__new__(SplashController)
    controller.model = model
    return controller


def test_catalogue_verification_runs_on_worker_thread(qtbot):
    prepared = object()
    worker_thread_ids = []

    def open_catalogue():
        worker_thread_ids.append(get_ident())
        return prepared

    controller = _controller_with_model(SimpleNamespace(open_catalogue=open_catalogue))

    result = controller._SplashController__verify_catalogue()

    assert result is prepared
    assert worker_thread_ids
    assert worker_thread_ids[0] != get_ident()


def test_catalogue_verification_propagates_worker_errors(qtbot):
    failure = OSError("catalogue unavailable")

    def open_catalogue():
        raise failure

    controller = _controller_with_model(SimpleNamespace(open_catalogue=open_catalogue))

    with pytest.raises(OSError, match="catalogue unavailable") as raised:
        controller._SplashController__verify_catalogue()

    assert raised.value is failure

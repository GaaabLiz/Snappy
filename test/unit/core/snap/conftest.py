import logging
from pathlib import Path

import pytest

from snappy.core.snap.storage import retained_originals


@pytest.fixture(scope="package", autouse=True)
def isolate_shared_retained_originals(tmp_path_factory):
    """Share retained state between catalogues in a test, never with the user home."""
    original = retained_originals.shared_registry_path
    shared = tmp_path_factory.mktemp("snappy-shared-state") / Path(
        retained_originals.SHARED_RETAINED_ORIGINALS_FILENAME
    )
    retained_originals.shared_registry_path = lambda: shared
    yield
    retained_originals.shared_registry_path = original


@pytest.fixture(autouse=True)
def capture_engine_logs(monkeypatch):
    """Allow pytest to capture records even when the GUI configures its own handlers."""
    monkeypatch.setattr(logging.getLogger("PylizLib"), "propagate", True)

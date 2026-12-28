"""Verify the engine is usable outside the desktop application."""

import subprocess
import sys


def test_engine_import_is_independent():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from snappy.core.snap import SnapshotCatalogue, SnapshotManager
assert SnapshotCatalogue.__module__ == "snappy.core.snap.catalogue"
assert SnapshotManager.__module__ == "snappy.core.snap.manager"
for name in ("PySide6", "pylizlib.core.os.snap", "snappy.application", "snappy.view"):
    assert name not in sys.modules, name
""",
        ],
        check=True,
    )

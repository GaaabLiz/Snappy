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


def test_application_uses_only_the_internal_snapshot_engine():
    """Reject old imports, including lazy imports and type-only references."""
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[4] / "snappy"
    violations = []
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [f"{node.module}.{alias.name}" for alias in node.names]
            else:
                continue
            if any((name + ".").startswith("pylizlib.core.os.snap.") for name in names):
                violations.append((path.relative_to(root), node.lineno))
    assert not violations

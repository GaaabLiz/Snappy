"""Architecture guards for the framework-independent core package."""

from __future__ import annotations

import ast
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
CORE_ROOT = REPO_ROOT / "snappy" / "core"
SNAP_ROOT = CORE_ROOT / "snap"
FORBIDDEN_MODULE_PREFIXES = (
    "PySide6",
    "PyQt5",
    "PyQt6",
    "qfluentwidgets",
    "pylizlib.qt",
    "pylizlib.qtfw",
    "snappy.application",
    "snappy.controller",
    "snappy.model",
    "snappy.view",
)


def _python_sources(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)


def _import_names(tree: ast.Module) -> list[str]:
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = ("." * node.level) + (node.module or "")
            names.append(base)
            if node.module in {"snappy", "pylizlib"}:
                names.extend(f"{base}.{alias.name}" for alias in node.names)
    return names


def _module_name(source: Path) -> str:
    parts = source.relative_to(REPO_ROOT).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _resolve_local_import(source: Path, name: str) -> Path | None:
    if name.startswith("."):
        package = _module_name(source)
        if source.name != "__init__.py":
            package = package.rpartition(".")[0]
        try:
            name = importlib.util.resolve_name(name, package)
        except ImportError:
            return None

    if name != "snappy" and not name.startswith("snappy."):
        return None
    candidate = REPO_ROOT.joinpath(*name.split("."))
    module_file = candidate.with_suffix(".py")
    package_init = candidate / "__init__.py"
    if module_file.is_file():
        return module_file
    if package_init.is_file():
        return package_init
    return None


def test_core_has_no_qt_or_mvc_application_imports() -> None:
    violations = []
    for source in _python_sources(CORE_ROOT):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for name in _import_names(tree):
            blocked = any(
                name == prefix or name.startswith(prefix + ".")
                for prefix in FORBIDDEN_MODULE_PREFIXES
            )
            if blocked:
                violations.append(f"{source.relative_to(REPO_ROOT)} imports {name}")

    message = "Core must stay independent of Qt and MVC/application layers:\n"
    assert not violations, message + "\n".join(violations)


def test_core_local_imports_resolve_inside_core() -> None:
    violations = []
    for source in _python_sources(CORE_ROOT):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for name in _import_names(tree):
            if not name.startswith(".") and not name.startswith("snappy"):
                continue
            resolved = _resolve_local_import(source, name)
            if resolved is None:
                violations.append(
                    f"{source.relative_to(REPO_ROOT)} imports unresolved local module {name}"
                )
            elif CORE_ROOT not in resolved.parents:
                violations.append(f"{source.relative_to(REPO_ROOT)} imports outside core: {name}")

    message = "Core imports must resolve to modules inside snappy.core:\n"
    assert not violations, message + "\n".join(violations)


def test_snap_only_imports_snappy_modules_from_inside_snap() -> None:
    violations = []
    for source in _python_sources(SNAP_ROOT):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for name in _import_names(tree):
            if not name.startswith(".") and not name.startswith("snappy"):
                continue
            resolved = _resolve_local_import(source, name)
            if resolved is None:
                violations.append(
                    f"{source.relative_to(REPO_ROOT)} imports unresolved local module {name}"
                )
            elif SNAP_ROOT not in resolved.parents:
                violations.append(f"{source.relative_to(REPO_ROOT)} imports outside snap: {name}")

    message = "snappy.core.snap must depend only on modules inside itself:\n"
    assert not violations, message + "\n".join(violations)


def test_snap_imports_without_qt_in_a_clean_subprocess() -> None:
    blocker = r"""
import importlib.abc
import sys

blocked = ("PySide6", "PyQt5", "PyQt6", "qfluentwidgets", "pylizlib.qt", "pylizlib.qtfw")
class BlockQt(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == name or fullname.startswith(name + ".") for name in blocked):
            raise AssertionError(f"Qt import attempted: {fullname}")
        return None

sys.meta_path.insert(0, BlockQt())
import snappy.core.snap
"""
    result = _run_clean_subprocess(blocker)
    assert result.returncode == 0, (
        "snappy.core.snap must import without loading or attempting Qt.\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def _run_clean_subprocess(script: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_scripts_import_without_qt_or_mvc_in_a_clean_subprocess() -> None:
    blocker = r"""
import importlib.abc
import pkgutil
import sys

blocked = (
    "PySide6", "PyQt5", "PyQt6", "qfluentwidgets", "pylizlib.qt", "pylizlib.qtfw",
    "snappy.application", "snappy.controller", "snappy.model", "snappy.view",
)
class BlockForbidden(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == name or fullname.startswith(name + ".") for name in blocked):
            raise AssertionError(f"Forbidden import attempted: {fullname}")
        return None

sys.meta_path.insert(0, BlockForbidden())
import snappy.core.scripts as scripts
for module in pkgutil.walk_packages(scripts.__path__, scripts.__name__ + "."):
    __import__(module.name)
"""
    result = _run_clean_subprocess(blocker)
    assert result.returncode == 0, (
        "Every snappy.core.scripts module must import without Qt or MVC/application.\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )

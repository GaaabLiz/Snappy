"""Architecture guards for the framework-independent core package."""

from __future__ import annotations

import ast
import importlib.util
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


def _import_names(tree: ast.Module, source: Path) -> list[str]:
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = ("." * node.level) + (node.module or "")
            base = importlib.util.resolve_name(
                base, ".".join(source.parent.relative_to(REPO_ROOT).parts)
            )
            names.append(base)
            if base in {"snappy", "pylizlib"}:
                names.extend(f"{base}.{alias.name}" for alias in node.names)
    return names


def _resolve_local_import(name: str) -> Path | None:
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
        for name in _import_names(tree, source):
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
        for name in _import_names(tree, source):
            if not name.startswith("snappy"):
                continue
            resolved = _resolve_local_import(name)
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
        for name in _import_names(tree, source):
            if not name.startswith("snappy"):
                continue
            resolved = _resolve_local_import(name)
            if resolved is None:
                violations.append(
                    f"{source.relative_to(REPO_ROOT)} imports unresolved local module {name}"
                )
            elif SNAP_ROOT not in resolved.parents:
                violations.append(f"{source.relative_to(REPO_ROOT)} imports outside snap: {name}")

    message = "snappy.core.snap must depend only on modules inside itself:\n"
    assert not violations, message + "\n".join(violations)

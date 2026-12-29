"""Keep the script model and views independent of orchestration layers."""

from __future__ import annotations

import ast
from importlib.util import resolve_name
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
MODEL_ROOT = REPO_ROOT / "snappy" / "model"
VIEW_ROOT = REPO_ROOT / "snappy" / "view"
PRODUCTION_ROOT = REPO_ROOT / "snappy"


def _sources(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            package = ".".join(path.parent.relative_to(REPO_ROOT).parts)
            module = resolve_name("." * node.level + (node.module or ""), package)
            names.append(module)
            names.extend(f"{module}.{alias.name}" for alias in node.names)
    return names


def _blocked(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == prefix or name.startswith(prefix + ".") for prefix in prefixes)


def test_script_model_does_not_import_views_controllers_or_widgets() -> None:
    forbidden = (
        "snappy.view",
        "snappy.controller",
        "PySide6.QtWidgets",
        "PyQt5",
        "PyQt6",
        "qfluentwidgets",
    )
    violations = []
    for source in _sources(MODEL_ROOT):
        if not (source.parent.name in {"scripts", "script_management"} or "script" in source.stem):
            continue
        violations.extend(
            f"{source.relative_to(REPO_ROOT)} imports {name}"
            for name in _imports(source)
            if _blocked(name, forbidden)
        )
    assert not violations, "Script model must not depend on views or widgets:\n" + "\n".join(
        violations
    )


def test_views_do_not_import_controllers() -> None:
    violations = []
    for source in _sources(VIEW_ROOT):
        violations.extend(
            f"{source.relative_to(REPO_ROOT)} imports {name}"
            for name in _imports(source)
            if _blocked(name, ("snappy.controller",))
        )
    assert not violations, "Views must not depend on controllers:\n" + "\n".join(violations)


def test_views_do_not_access_or_import_concrete_stores() -> None:
    violations = []
    for source in _sources(VIEW_ROOT):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "store":
                violations.append(f"{source.relative_to(REPO_ROOT)} accesses .store")
            elif isinstance(node, ast.ImportFrom):
                imported = [node.module or ""] + [alias.name for alias in node.names]
                for name in imported:
                    if name.endswith("Store") or ".stores." in name or name.endswith(".stores"):
                        violations.append(
                            f"{source.relative_to(REPO_ROOT)} imports concrete store {name}"
                        )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if ".stores." in alias.name or alias.name.endswith(".stores"):
                        violations.append(
                            f"{source.relative_to(REPO_ROOT)} imports concrete store {alias.name}"
                        )
    assert not violations, "Views must avoid direct access to stores:\n" + "\n".join(violations)


def test_production_has_no_script_management_package_or_script_runtime() -> None:
    violations = []
    for source in _sources(PRODUCTION_ROOT):
        relative = source.relative_to(PRODUCTION_ROOT)
        if "resources" in relative.parts or "_generated" in relative.parts:
            continue
        if "script_management" in relative.parts:
            violations.append(f"legacy package remains: {relative}")
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "ScriptRuntime":
                violations.append(f"{relative} references ScriptRuntime")
            elif isinstance(node, ast.ClassDef) and node.name == "ScriptRuntime":
                violations.append(f"{relative} defines ScriptRuntime")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and "script_management" in node.module
            ):
                violations.append(f"{relative} imports legacy path {node.module}")
            elif isinstance(node, ast.Attribute) and node.attr == "ScriptRuntime":
                violations.append(f"{relative} references ScriptRuntime")
    assert not violations, "Production must remove legacy script management:\n" + "\n".join(
        violations
    )

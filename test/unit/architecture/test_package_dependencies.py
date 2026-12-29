"""Keep core macro packages acyclic and the snapshot core independent."""

import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "snappy" / "core"
PACKAGES = {
    path.name for path in CORE.iterdir() if path.is_dir() and not path.name.startswith("__")
}


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(CORE.parent.parent).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imports(path: Path) -> set[str]:
    module = _module_name(path)
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    result = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            result.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                resolved = ".".join(base[: len(base) - node.level + 1])
                if node.module:
                    resolved = f"{resolved}.{node.module}" if resolved else node.module
            else:
                resolved = node.module or ""
            result.add(resolved)
            result.update(f"{resolved}.{alias.name}" for alias in node.names if resolved)
    return result


def _edges() -> dict[str, set[str]]:
    edges = {package: set() for package in PACKAGES}
    for source in CORE.rglob("*.py"):
        owner = source.relative_to(CORE).parts[0]
        if owner not in edges:
            continue
        for imported in _imports(source):
            prefix = "snappy.core."
            if imported.startswith(prefix):
                target = imported[len(prefix) :].split(".", 1)[0]
                if target in PACKAGES and target != owner:
                    edges[owner].add(target)
    return edges


def test_core_macro_packages_have_no_dependency_cycles() -> None:
    edges = _edges()
    cycles = []

    def visit(package: str, path: list[str], active: set[str]) -> None:
        if package in active:
            cycles.append(" -> ".join(path + [package]))
            return
        for dependency in edges[package]:
            visit(dependency, path + [package], active | {package})

    for package in sorted(PACKAGES):
        visit(package, [], set())
    assert not cycles, "Core package dependency cycles:\n" + "\n".join(sorted(set(cycles)))


def test_snap_has_no_outgoing_dependencies_to_other_core_packages() -> None:
    outgoing = sorted(_edges()["snap"])
    assert not outgoing, "snappy.core.snap imports other core macro packages: " + ", ".join(
        outgoing
    )

"""Generate or verify deterministic Python modules from the user manuals."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from pprint import pformat

ROOT = Path(__file__).resolve().parents[1]
MANUALS = ROOT / "manuals"
TITLE = re.compile(r"^#\s+(.+?)\s*#*\s*$", re.MULTILINE)


def load_sources() -> tuple[dict, dict[str, dict[str, str]]]:
    index = json.loads((MANUALS / "index.json").read_text(encoding="utf-8"))
    articles: dict[str, dict[str, str]] = {"it": {}, "en": {}}
    ids: set[str] = set()
    for section in index["sections"]:
        for article in section["articles"]:
            topic_id, relative_path = article["id"], article["path"]
            if topic_id in ids:
                raise ValueError(f"duplicate topic id: {topic_id}")
            ids.add(topic_id)
            for language in articles:
                path = MANUALS / language / relative_path
                source = path.read_text(encoding="utf-8")
                match = TITLE.search(source)
                if match is None:
                    raise ValueError(f"missing H1: {path.relative_to(ROOT)}")
                articles[language][topic_id] = source
    return index, articles


def module_text(name: str, value) -> str:
    return (
        '"""Generated from manuals/ by make gen-manuals-module. Do not edit."""\n'
        "# ruff: noqa: E501\n\n"
        f"{name} = {pformat(value, width=100, sort_dicts=False)}\n"
    )


def generate() -> tuple[Path, ...]:
    index, articles = load_sources()
    titles = {}
    for section in index["sections"]:
        for article in section["articles"]:
            titles[article["id"]] = {
                lang: TITLE.search(articles[lang][article["id"]]).group(1).strip()
                for lang in ("it", "en")
            }
    outputs = {
        ROOT / "snappy/application/resources/manuals_index.py": (
            "INDEX",
            {"version": index["version"], "sections": index["sections"], "titles": titles},
        ),
        ROOT / "snappy/application/resources/manuals_it.py": ("ARTICLES", articles["it"]),
        ROOT / "snappy/application/resources/manuals_en.py": ("ARTICLES", articles["en"]),
    }
    for path, (name, value) in outputs.items():
        path.write_text(module_text(name, value), encoding="utf-8", newline="\n")
    return tuple(outputs)


def check() -> None:
    index, articles = load_sources()
    titles = {
        entry["id"]: {
            language: TITLE.search(articles[language][entry["id"]]).group(1).strip()
            for language in ("it", "en")
        }
        for section in index["sections"]
        for entry in section["articles"]
    }
    for language in ("it", "en"):
        module_path = ROOT / f"snappy/application/resources/manuals_{language}.py"
        namespace: dict = {}
        exec(compile(module_path.read_text(encoding="utf-8"), str(module_path), "exec"), namespace)
        if namespace["ARTICLES"] != articles[language]:
            raise SystemExit(f"generated manual module is stale: {module_path.name}")
    namespace = {}
    path = ROOT / "snappy/application/resources/manuals_index.py"
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), namespace)
    if namespace["INDEX"]["sections"] != index["sections"]:
        raise SystemExit("generated manuals_index.py is stale")
    if namespace["INDEX"]["titles"] != titles:
        raise SystemExit("generated manual title map is stale")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("generate", "check"))
    command = parser.parse_args().command
    if command == "generate":
        for path in generate():
            print(path.relative_to(ROOT))
    else:
        check()


if __name__ == "__main__":
    main()

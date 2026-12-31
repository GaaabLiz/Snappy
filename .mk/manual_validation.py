"""Structural validation for the bilingual Snappy manual source."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit

LANGUAGES = ("it", "en")
ARTICLE_ID = re.compile(r"^[a-z0-9]+(?:[.-][a-z0-9]+)*$")
H1 = re.compile(r"^#\s+.+?\s*#*\s*$", re.MULTILINE)
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.MULTILINE)
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
PLACEHOLDER = re.compile(
    r"\b(?:TODO|TBD|Lorem ipsum|translate me|to be written|placeholder text)\b",
    re.IGNORECASE,
)
FENCE = re.compile(r"^\s*(```|~~~).*?^\s*\1\s*$", re.MULTILINE | re.DOTALL)


def _slugify(heading: str) -> str:
    value = re.sub(r"[`*_~]", "", heading).strip().casefold()
    value = re.sub(r"[^\w\- ]", "", value, flags=re.UNICODE)
    return re.sub(r"[\s-]+", "-", value).strip("-")


def _heading_anchors(markdown: str) -> set[str]:
    anchors: set[str] = set()
    counts: Counter[str] = Counter()
    for match in HEADING.finditer(markdown):
        slug = _slugify(match.group(2))
        suffix = counts[slug]
        counts[slug] += 1
        anchors.add(slug if suffix == 0 else f"{slug}-{suffix}")
    return anchors


def validate_manuals(root: Path) -> tuple[dict[str, int], list[str]]:
    """Return summary values and all structural validation errors."""
    root = root.resolve()
    manuals = root / "snappy" / "manuals"
    index_path = manuals / "index.json"
    errors: list[str] = []
    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        return {}, [f"{index_path}: {error}"]

    try:
        from qfluentwidgets import FluentIcon
    except ImportError as error:
        return {}, [f"Cannot validate Fluent icons without QFluentWidgets: {error}"]

    if data.get("version") != 1 or not isinstance(data.get("sections"), list):
        errors.append("index.json: expected version 1 and a sections list")
        return {}, errors

    section_ids: set[str] = set()
    article_ids: set[str] = set()
    article_paths: set[str] = set()
    entries: list[tuple[str, str, str]] = []
    for section_number, section in enumerate(data["sections"], start=1):
        location = f"index.json: section {section_number}"
        section_id = section.get("id")
        if not isinstance(section_id, str) or not ARTICLE_ID.fullmatch(section_id):
            errors.append(f"{location}: invalid section id {section_id!r}")
        elif section_id in section_ids:
            errors.append(f"{location}: duplicate section id {section_id!r}")
        else:
            section_ids.add(section_id)
        icon_name = section.get("icon")
        if not isinstance(icon_name, str) or not hasattr(FluentIcon, icon_name):
            errors.append(f"{location}: unknown FluentIcon {icon_name!r}")
        titles = section.get("title")
        if not isinstance(titles, dict) or any(
            not isinstance(titles.get(language), str) or not titles[language].strip()
            for language in LANGUAGES
        ):
            errors.append(f"{location}: localized section titles are required")
        section_articles = section.get("articles")
        if not isinstance(section_articles, list) or not section_articles:
            errors.append(f"{location}: at least one article is required")
            continue
        for entry in section_articles:
            topic_id = entry.get("id")
            relative_path = entry.get("path")
            entry_location = f"index.json: {topic_id or relative_path or section_id}"
            if not isinstance(topic_id, str) or not ARTICLE_ID.fullmatch(topic_id):
                errors.append(f"{entry_location}: invalid article id")
            elif topic_id in article_ids:
                errors.append(f"{entry_location}: duplicate article id")
            else:
                article_ids.add(topic_id)
            if not isinstance(relative_path, str) or not relative_path.endswith(".md"):
                errors.append(f"{entry_location}: article path must be a relative Markdown path")
                continue
            normalized = posixpath.normpath(relative_path)
            if (
                normalized != relative_path
                or relative_path.startswith("/")
                or normalized.startswith("../")
            ):
                errors.append(f"{entry_location}: unsafe or non-normalized path")
                continue
            if relative_path in article_paths:
                errors.append(f"{entry_location}: duplicate article path")
            article_paths.add(relative_path)
            entries.append((topic_id, relative_path, section_id))

    articles: dict[tuple[str, str], str] = {}
    sizes: dict[str, int] = {language: 0 for language in LANGUAGES}
    for language in LANGUAGES:
        language_root = manuals / language
        if not language_root.is_dir():
            errors.append(f"Missing language directory: {language_root}")
            continue
        expected = set(article_paths)
        actual = {
            path.relative_to(language_root).as_posix() for path in language_root.rglob("*.md")
        }
        for missing in sorted(expected - actual):
            errors.append(f"Missing {language} article: {missing}")
        for orphan in sorted(actual - expected):
            errors.append(f"Orphaned {language} article: {orphan}")
        for _topic_id, relative_path, _section_id in entries:
            path = language_root / relative_path
            if not path.is_file():
                continue
            try:
                markdown = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as error:
                errors.append(f"{language}/{relative_path}: cannot read UTF-8: {error}")
                continue
            sizes[language] += path.stat().st_size
            if len(H1.findall(markdown)) != 1:
                errors.append(f"{language}/{relative_path}: expected exactly one H1")
            if len(markdown.strip()) < 120:
                errors.append(f"{language}/{relative_path}: article is too short")
            if PLACEHOLDER.search(markdown):
                errors.append(f"{language}/{relative_path}: placeholder text is not allowed")
            articles[(language, relative_path)] = markdown

    for language in LANGUAGES:
        for _topic_id, relative_path, _section_id in entries:
            markdown = articles.get((language, relative_path))
            if markdown is None:
                continue
            source = FENCE.sub("", markdown)
            source_directory = f"{language}/{posixpath.dirname(relative_path)}"
            for link_match in MARKDOWN_LINK.finditer(source):
                destination = link_match.group(1).strip().strip("<>")
                parsed = urlsplit(destination)
                if parsed.scheme or parsed.netloc:
                    errors.append(
                        f"{language}/{relative_path}: external links are not allowed "
                        f"({destination})"
                    )
                    continue
                decoded_path = unquote(parsed.path)
                resolved = posixpath.normpath(posixpath.join(source_directory, decoded_path))
                if decoded_path.startswith("/") or resolved == ".." or resolved.startswith("../"):
                    errors.append(f"{language}/{relative_path}: link escapes manual package")
                    continue
                if link_match.group(0).startswith("!"):
                    if not resolved.startswith("assets/images/"):
                        errors.append(
                            f"{language}/{relative_path}: image must be under assets/images"
                        )
                    elif not (manuals / resolved).is_file():
                        errors.append(f"{language}/{relative_path}: missing image {resolved}")
                    continue
                if not decoded_path:
                    target_markdown = markdown
                    target_path = relative_path
                else:
                    if not resolved.startswith(f"{language}/"):
                        errors.append(
                            f"{language}/{relative_path}: article link leaves the language tree"
                        )
                        continue
                    target_path = resolved.removeprefix(f"{language}/")
                    if not target_path.endswith(".md"):
                        errors.append(
                            f"{language}/{relative_path}: article link must target a Markdown file"
                        )
                        continue
                    target_markdown = articles.get((language, target_path))
                    if target_markdown is None:
                        errors.append(f"{language}/{relative_path}: broken link to {target_path}")
                        continue
                if parsed.fragment and unquote(parsed.fragment) not in _heading_anchors(
                    FENCE.sub("", target_markdown)
                ):
                    errors.append(
                        f"{language}/{relative_path}: missing anchor #{parsed.fragment} "
                        f"in {target_path}"
                    )

    summary = {
        "categories": len(section_ids),
        "articles": len(entries),
        "it_articles": sum(("it", path) in articles for _, path, _ in entries),
        "en_articles": sum(("en", path) in articles for _, path, _ in entries),
        "markdown_bytes": sum(sizes.values()),
        "images": sum(1 for path in (manuals / "assets" / "images").rglob("*") if path.is_file())
        if (manuals / "assets" / "images").is_dir()
        else 0,
    }
    if sizes["it"] != sizes["en"]:
        # Different language text lengths are expected; report, don't fail.
        summary["it_markdown_bytes"] = sizes["it"]
        summary["en_markdown_bytes"] = sizes["en"]
    return summary, errors


def build_manual_title_indexes(root: Path) -> list[Path]:
    """Generate the tiny localized title maps shipped alongside the Markdown."""
    root = root.resolve()
    manuals = root / "snappy" / "manuals"
    data = json.loads((manuals / "index.json").read_text(encoding="utf-8"))
    outputs: list[Path] = []
    for language in LANGUAGES:
        titles: dict[str, str] = {}
        for section in data["sections"]:
            for entry in section["articles"]:
                path = manuals / language / entry["path"]
                source = path.read_text(encoding="utf-8")
                heading = H1.search(source)
                if heading is None:
                    raise ValueError(f"{path}: missing H1")
                titles[entry["id"]] = heading.group(0).lstrip("# ").rstrip(" #\r\n")
        output = manuals / f"titles.{language}.json"
        output.write_text(
            json.dumps(
                {"version": 1, "language": language, "titles": titles},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        outputs.append(output)
    return outputs


def build_manual_search_indexes(root: Path) -> list[Path]:
    """Build compact on-disk term indexes used by offline Help search."""
    sys.path.insert(0, str(root.resolve()))
    try:
        from snappy.model.manual import build_manual_search_indexes as build_indexes
    finally:
        sys.path.pop(0)
    return build_indexes(root.resolve() / "snappy" / "manuals")


def build_manual_checksum_manifest(root: Path) -> Path:
    """Write stable SHA-256 rows for every installed manual data resource."""
    root = root.resolve()
    manuals = root / "snappy" / "manuals"
    index = json.loads((manuals / "index.json").read_text(encoding="utf-8"))
    relative_paths = {
        "README.md",
        "index.json",
        "search.en.sqlite",
        "search.it.sqlite",
        "titles.en.json",
        "titles.it.json",
    }
    for language in LANGUAGES:
        for section in index["sections"]:
            for article in section["articles"]:
                relative_paths.add(f"{language}/{article['path']}")

    rows = []
    for relative_path in sorted(relative_paths):
        path = manuals / relative_path
        if not path.is_file():
            raise FileNotFoundError(f"Manual build resource is missing: {path}")
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(f"{checksum}  {relative_path}")
    manifest = manuals / "SHA256SUMS"
    manifest.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    args = argv or sys.argv[1:]
    root = Path(args[0]) if args else Path.cwd()
    summary, errors = validate_manuals(root)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(
        "Manual validation passed: "
        f"{summary['categories']} categories, "
        f"{summary['it_articles']} Italian articles, "
        f"{summary['en_articles']} English articles, "
        f"{summary['images']} images, "
        f"{summary['markdown_bytes']} Markdown bytes."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

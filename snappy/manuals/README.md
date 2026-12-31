# Maintaining the Snappy user manual

This folder is the source for Snappy's offline user manual. Keep the technical reference in the repository's root `docs/` directory. Each user article is a Markdown file in `it/` and `en/`; articles are readable directly in GitHub and packaged with the matching Snappy release.

## Add or change an article

1. Write one focused article in Markdown under `it/<category>/<kebab-case-name>.md`.
2. Write an equally complete, natural English version at the same relative path under `en/`.
3. Give each article exactly one H1. Use the interface label from the corresponding language and include prerequisites, steps, effects, and a way to verify the result when the topic is procedural.
4. Add both language paths to the matching section in `index.json` with one stable ID. IDs are used by navigation and the `HelpController.open_topic()` API; do not rename an ID when its title changes.
5. Link related articles with relative `.md` links. Use Markdown images only when a real screenshot resolves a concrete comprehension problem. Put shared images in `assets/images/`, keep them small, and add meaningful alt text.
6. Run `make validate-manuals` and inspect the links, UI names, and behavior against the code and tests.

For a new category, add its localized titles and a valid icon name to `index.json`, then add at least one translated article. The icon is checked against the installed QFluentWidgets `FluentIcon` class.

## Content rules

- State only behavior verified in Snappy's views, controllers, models, services, tests, and current UI.
- Describe destructive effects before the procedure and tell the reader how to check the destination.
- Keep Italian and English article paths paired. Do not copy article text into Python or the i18n dictionary.
- Use standard Markdown supported by GitHub and Qt's `QTextDocument`. GitHub callout syntax such as `> [!WARNING]` is converted to a labeled blockquote in the in-app reader.
- Do not add a remote image, script, stylesheet, or link dependency. The manual works offline.
- Avoid screenshots unless text cannot explain a visual task. There are no images in the initial corpus; compressed article data keeps the reader within its memory budget.

## Validation and packaging

`make validate-manuals` checks JSON structure, unique IDs, Fluent icons, mirrored language paths, H1 headings, relative links and anchors, image files, orphaned pages, empty content, and placeholder text. It prints the number of categories and articles per language and the uncompressed Markdown byte count.

`make build-manual-index` generates `titles.it.json`, `titles.en.json`, and the two `search.<language>.sqlite` inverted indexes from Markdown. These files are ignored build artifacts; Markdown remains the only source for article titles and search text. The package reader reads H1 lines directly in a source checkout so edits are visible when the index refreshes, and uses the compact title maps plus disk-backed term index in installed releases. In development it rebuilds a cached search index only when article or index file metadata changes. Search performs indexed term lookups and reads candidate articles only. `make build-uv`, `make build-exe`, and `make build-exe-onefile` generate all indexes automatically.

Setuptools includes the Markdown, JSON, and SQLite files from this package. PyInstaller collects the same package data for both folder and one-file builds. Build artifacts must preserve the `it/`, `en/`, and `assets/` directories under `snappy/manuals/`. The reader uses package resources through `importlib.resources`, so a release does not need a Git checkout or network access.

`SHA256SUMS` records the generated SHA-256 values for every manual data file. Refresh it with `make build-manual-index` after editing an article, the index, or the generated search resources. CI verifies the manifest against both checked-out files and installed wheel/source artifacts before testing offline search.

For package verification, build the wheel and source distribution, install each into an isolated environment, and verify that `importlib.resources.files("snappy.manuals")` can read `index.json` and one article in each language. For standalone releases, run the app from a directory without the checkout and with networking unavailable. Compare SHA-256 values of packaged Markdown files with the source files from the build commit.

## Memory and performance

The agreed ceiling is **2,000,000 additional bytes** for the Help system. The app creates its Help reader, navigation tree, index metadata, search connection, and article document on first visit. The packaged search index stays on disk and uses a bounded SQLite page cache; each query reads matching article candidates only. The Qt reader replaces the active document when navigation changes. There are no manual images in the current version.

When adding content, avoid unneeded large tables and images. Measure process RSS/private memory before and after the first visit, during searches and repeated navigation, and after leaving Help. Include Qt-native allocations and repeat the same sequence against a baseline Snappy build. Record the platform, build mode, article, search count, navigation count, peak, and release behavior. Do not report the budget as met unless those measurements show it.

## Contextual opening

The controller accepts stable topic IDs:

```python
help_controller.open_topic("snapshots.install")
help_controller.open_topic("scripts.editor")
help_controller.open_topic("mcp.configuration")
help_controller.open_topic("backups.restore")
```

The article ID and translated file path both appear in `index.json`.

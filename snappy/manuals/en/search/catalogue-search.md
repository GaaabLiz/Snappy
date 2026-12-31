# Search snapshot files and content

The **Search** page searches stored snapshots without installing them. It is separate from the Help manual search and from the Catalogue field, which filters snapshot rows.

## Run a search

1. Open **Search** and enter a query.
2. Choose a **Target**: **File name**, **File name or relative path**, or **File content**. File content is selected by default.
3. Choose **Text** or **Regex**. Text is the default. For text queries, **Case sensitive** and **Match whole word** are available under the search settings button; those controls do not apply to regex.
4. Choose one or more snapshots, or leave **All Snapshots** selected.
5. Choose file extensions, then select **Start**. **Any extension** clears the extension restriction.
6. Review the result paths, match locations, and previews. Double-click a result to inspect it.

Use a narrow snapshot scope and extension list for large catalogues. Hidden files and folders are excluded by default; change **Settings → Search → Include hidden items** to include them. Regex searches have a configurable per-match timeout and a maximum total duration. If a search reaches its duration limit, Snappy keeps results found so far and reports the stop condition.

Saved search runs are listed in the page and can be reopened or removed from their context menu. See [search settings](../settings/search-scripts-and-favorites.md).

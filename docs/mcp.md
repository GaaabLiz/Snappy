# Snappy MCP

In Snappy, open **Settings → MCP**, enable the server and create a token for the client.
Use Streamable HTTP at `http://127.0.0.1:8765/mcp` with the header
`Authorization: Bearer <token>`. Use the port shown in Settings if you changed it.
Keep Snappy open with the catalogue you want to query.

**Concurrent MCP searches** allows 1 to 4 searches at a time (default 1). Additional
searches fail immediately when all slots are busy. Lowering the limit leaves ongoing
searches running. Metadata and snapshot listing requests do not use search slots.

| Tool | Purpose |
| --- | --- |
| `list_snapshots` | Read the catalogue shown in Snappy, using `limit` and `offset` to page through it. |
| `refresh_catalogue` | Run the standard dashboard refresh and wait for updated catalogue metadata before searching. A busy dashboard rejects the request. |
| `get_active_operations` | Read current dashboard catalogue work, including synchronization, phase and progress when available. An empty list means no dashboard catalogue operation is running. |
| `get_mcp_activity` | Summarize tool usage from the newest 500 audit records within 90 days. Set `limit` to control how many recent requests are shown. |
| `list_tags` | List tags by snapshot count, with `limit`, `offset` and `next_offset` for pagination. Counts use the last dashboard refresh. |
| `get_catalogue_health` | Check catalogue access and unreadable snapshot metadata now, alongside the last dashboard refresh. |
| `get_catalogue_summary` | Read the snapshot count, most-used tags, and newest backups from the same dashboard refresh. |
| `get_snapshot` | Read the details of a snapshot by ID, including its associated folders and custom fields. |
| `list_snapshot_files` | List a snapshot’s stored folders and files by `snapshot_id`, using `limit` and `offset` to page through them. |
| `list_snapshot_backups` | List backups and exports for a `snapshot_id`, using `limit` and `offset` to page through them. |
| `search_snapshot_content` | Search stored file contents or names. Use `mode` for text or regex, `target` for content or name, and `snapshot_ids` to narrow the scope. |
| `search_snapshot_metadata` | Find snapshots by ID or descriptive text, originating platform, tags, author, and creation or edit date. |
| `compare_snapshot_to_source` | Compare stored files with the current original or mapped folders. Returns paginated additions, removals and byte-level changes, with scan issues by folder. |
| `compare_snapshot` | Compare files in two Snappy ZIP backups, identified by `before_backup` and `after_backup` in the configured backup folder. |
| `find_empty_or_unavailable_snapshots` | Check stored snapshot contents. Separately report snapshots with no files and snapshots whose metadata or files cannot be accessed. |
| `find_missing_sources` | Check local source folders now. Optionally select a snapshot by ID. Returns missing, inaccessible, unmapped or incompatible sources with pagination. |
| `verify_snapshot_integrity` | Read the stored files and verify them against available integrity manifests by snapshot ID. A readable snapshot with missing manifests is marked partial. |
| `install_snapshot` | Install a snapshot by `snapshot_id` after confirming the installation in the Snappy window. |

The snapshot list and metadata come from the last successful dashboard refresh. Press **F5**
to pick up changes made by another Snappy instance. Search reads the stored contents through
pylizlib, then returns matches with their snapshot ID, relative path, line and preview where available.
A response marked `partial` includes the scan limits or snapshots that could not be read. Use
`next_offset` when present. The MCP page shows up to 500 recent tool requests from the last 90 days.

The catalogue summary counts readable snapshots and lists unreadable snapshot IDs separately.
Tag usage counts each tag once per snapshot and groups case variants. Backups are ordered
by their creation date and follow the dashboard's backup count, which counts identified
backups and excludes exports. Use `tag_limit` and `backup_limit` to control the lists.
An unavailable backup inventory yields a null backup count and a partial summary.

The health check separates a live metadata scan from the last successful dashboard refresh.
The live check can report `ok`, `degraded`, `busy` or `unavailable`. It checks catalogue
access and snapshot metadata. The backup inventory status comes from the dashboard refresh.

Metadata search uses the last successful dashboard refresh and combines the supplied filters.
Text matching ignores case, and each requested tag must match a complete stored tag.
Use inclusive `YYYY-MM-DD` date bounds. For example, use `platform: "Windows"`,
`tags: ["lavoro"]` and `modified_from` set to the first day of the desired range.
The modification filters refer to catalogue edits. The response includes the separate
last synchronization date.

Each file-listing entry includes a `relative_path` from the snapshot root and a `type`
of `directory` or `file`. Paths include the stored association folder name. The catalogue
lock protects each page read. Retry if the catalogue is busy, and start again at offset 0
if the snapshot changes between pages.

The backup listing filters the last dashboard inventory by archive snapshot ID, including
archives retained after a snapshot was removed from the catalogue. It includes exports
and returns the newest archives first. Use the returned `filename` with `compare_snapshot`.
If the backup inventory is unavailable, the response has a null total and is marked partial.

Backup comparison matches files by association ID and relative path within that folder.
It returns counts and a page of added, removed and modified files, ordered by association ID
and path. Set `include_diff` to get unified text diffs for modified files on the page.
Binary and oversized versions carry a diff status. Text previews can be truncated.
Use unchanged archives for subsequent pages and retry if the catalogue is busy.

Installation follows the catalogue menu's local folder mapping, confirmation, merge or
replace settings, automatic backups and progress bar. The call waits for the dashboard
workflow and its refresh. A competing installation request is rejected while a confirmation
or installation is active. Once submitted to the dashboard, the request follows the local
confirmation and cancellation controls even if the client disconnects.

The installation returns `installed`, `cancelled`, or `installed_with_warning` when the
files were installed but the catalogue reports a completion warning. A request that fails
before installation returns an MCP tool error.

For a client on another computer, use an HTTPS reverse proxy on the same host as Snappy.
Route only `/mcp` to the loopback address, restrict access to the intended LAN or VPN,
forward the bearer authorization header, and set the upstream Host header to
`127.0.0.1:8765` (or your configured port). The client uses the proxy's HTTPS URL with the same token.

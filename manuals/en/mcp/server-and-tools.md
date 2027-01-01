# Connect an MCP client and use its tools

Snappy exposes the active catalogue through a local Model Context Protocol server using Streamable HTTP. The default endpoint is `http://127.0.0.1:8765/mcp`. The listener is disabled by default and binds to the local loopback address. Clients must send a valid bearer token.

## Authorize a client

1. Open **Settings → MCP** and enable **Enable MCP server**.
2. Check the endpoint. Use **MCP port → Change** to select a port from 1024 to 65535 if needed.
3. Under **MCP client access**, choose **Create token**, enter a client name, and save the token in that client's protected configuration. Snappy shows the token once and can copy it to the clipboard.
4. Configure the client for Streamable HTTP at the endpoint and pass `Authorization: Bearer <token>`.
5. Open **MCP** in Snappy to inspect server state and recent requests.

Reusing a client name replaces its token, so the prior credential stops working. Use **Revoke token** when a client should lose access. Treat the bearer token as an access credential. The `install_snapshot` tool can write to associated local folders and requires Snappy's confirmation flow.

## Tool reference and examples

Every tool below accepts a validated JSON object of arguments. A `snapshot_id` is a non-empty ID up to 255 characters. `offset` defaults to 0 and cannot be negative; `limit` defaults to 50 and must be 1–200. Paginated results report a total and, while more results remain, `next_offset`; use that value in the next call. `search_snapshot_content` also caps `offset` at 10,000. Replace sample IDs and filenames with values returned by Snappy.

| Tool | Arguments and example | Result and effect |
|---|---|---|
| `list_snapshots` | `offset`, `limit`; `{"offset":0,"limit":25}` | Snapshot metadata, total, unreadable IDs, and partial-catalogue status. |
| `list_tags` | `offset`, `limit`; `{"offset":0,"limit":25}` | Tags ordered by associated snapshot count, with totals and unreadable IDs. |
| `get_catalogue_summary` | `tag_limit` defaults to 10 and `backup_limit` to 5; each 0–100. `{"tag_limit":10,"backup_limit":5}` | Snapshot count, most-used tags, recent backups, and partial status. |
| `get_catalogue_health` | No arguments; `{}` | A live catalogue access check plus diagnostics from the last dashboard refresh. |
| `get_mcp_activity` | `limit` defaults to 20, maximum 200; `{"limit":20}` | Request totals, counts by tool, and recent request status and duration. |
| `get_active_operations` | No arguments; `{}` | Current dashboard catalogue work, phases, start times, and available progress. |
| `refresh_catalogue` | No arguments; `{}` | Requests a dashboard refresh. It changes loaded dashboard data, not snapshot contents. |
| `get_snapshot` | `snapshot_id`; `{"snapshot_id":"snapshot-id-from-list"}` | Metadata, custom fields, and associated folders for one snapshot. |
| `list_snapshot_files` | `snapshot_id`, `offset`, `limit`; `{"snapshot_id":"snapshot-id-from-list","offset":0,"limit":50}` | Relative stored paths, entry types, total count, and pagination. Restart paging if the snapshot changes. |
| `list_snapshot_backups` | `snapshot_id`, `offset`, `limit`; `{"snapshot_id":"snapshot-id-from-list","offset":0,"limit":50}` | Backup and export archive names, types, dates, export flags, and pagination. |
| `search_snapshot_content` | `query` 1–2048 characters; `mode` is `text` (default) or `regex`; `target` is `content` (default) or `name`; optional `snapshot_ids` has at most 100 IDs; `offset` 0–10,000, `limit`. `{"query":"settings","mode":"text","target":"name","snapshot_ids":["snapshot-id-from-list"],"offset":0,"limit":25}` | Matching file names or content with paths, line numbers and previews; includes scan issues and pagination. Omit IDs to search the active catalogue. |
| `search_snapshot_metadata` | Optional `query`, `platform`, `tags`, `author`, and date filters. Text values must be 1–255 characters; `platform` is exact; every supplied exact tag must match (up to 50); `query` and `author` are substrings. `created_from`, `created_to`, `modified_from`, and `modified_to` are inclusive dates (`YYYY-MM-DD`). Supplied filters combine with AND; plus `offset`, `limit`. `{"platform":"Windows","tags":["work"],"modified_from":"2026-12-01","offset":0,"limit":25}` | Snapshot metadata matching all supplied filters, total, unreadable IDs, and pagination. |
| `compare_snapshot` | Required `before_backup` and `after_backup` archive filenames from the configured backup folder (1–255 characters each); `include_diff` defaults false; `offset`, `limit`. `{"before_backup":"before.zip","after_backup":"after.zip","include_diff":true,"offset":0,"limit":25}` | Added, removed, and modified paths with counts; optionally includes unified text diffs for changed files on this page. |
| `compare_snapshot_to_source` | `snapshot_id`, `offset`, `limit`; `{"snapshot_id":"snapshot-id-from-list","offset":0,"limit":50}` | Stored files compared with current associated local folders; returns counts, relative paths, scan issues, and pagination. |
| `install_snapshot` | `snapshot_id`; `{"snapshot_id":"snapshot-id-from-list"}` | Requests the normal in-app installation and confirmation flow. Confirming can write to associated local folders. |
| `verify_snapshot_integrity` | `snapshot_id`; `{"snapshot_id":"snapshot-id-from-list"}` | Stored-data integrity status and count of associations without a manifest. |
| `find_missing_sources` | Optional `snapshot_id`, `offset`, `limit`; `{"snapshot_id":"snapshot-id-from-list","offset":0,"limit":50}` | Checks original or mapped source-folder access and returns issues and checked count. Omit the ID to check all snapshots. |
| `find_empty_or_unavailable_snapshots` | `offset`, `limit`; `{"offset":0,"limit":50}` | Finds snapshots with no files and snapshots whose stored content is inaccessible, with separate statuses and counts. |

## Practical procedures

1. Start with `get_catalogue_health`. If the dashboard may be stale, call `refresh_catalogue`, wait for `get_active_operations` to report no active refresh, then check health again.
2. Browse with `list_snapshots`, inspect one result with `get_snapshot`, and use `list_snapshot_files` or `list_snapshot_backups` to review its stored paths and available archives. Continue each page with `next_offset`.
3. Use `search_snapshot_metadata` for names, authors, platform, tags, or date ranges. Use `search_snapshot_content` with `target:"name"` for paths or `target:"content"` for stored file text. Start with `mode:"text"`; use `regex` only for a valid pattern. Supply snapshot IDs to narrow the scan.
4. Compare a stored snapshot with today's local folders using `compare_snapshot_to_source`. Compare two ZIP versions using `list_snapshot_backups` to find their filenames, then call `compare_snapshot`; enable `include_diff` for a text patch on the returned page.
5. Before recovery, call `verify_snapshot_integrity` and, when needed, `find_missing_sources` or `find_empty_or_unavailable_snapshots`. To install, call `install_snapshot`, then read Snappy's confirmation and destination list and confirm the operation in the app.
6. Diagnose client use with `get_mcp_activity`. If a search is rejected because all worker slots are occupied, wait and retry; the **Concurrent MCP searches** setting controls the available slots.

Every request is recorded in MCP request history unless storage is unavailable. Clear that history separately under **Settings → MCP**. Treat `install_snapshot` as a write tool even though the app still requires a user confirmation.

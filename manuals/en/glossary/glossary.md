# Snappy glossary

| Term | Meaning |
|---|---|
| Snapshot | A named capture of selected local folders and their metadata. See [create a snapshot](../snapshots/create-edit.md). |
| Catalogue | The directory and loaded list where Snappy stores snapshot data. |
| Backup | A separate safety archive of a snapshot directory or associated local folders. |
| Install | Copy a stored snapshot into its associated local destinations. Installation can replace or clear local files. |
| Restore | Put a backup archive back into the catalogue or its original local destinations. |
| Recover | Restore an associated-folder backup into another chosen folder. |
| Associated folder | A local path recorded on a snapshot and used for comparison and installation. |
| Compare | Report added, modified, and removed files between stored snapshot data and current local sources. |
| Integrity | A check of available stored-data integrity manifests, separate from comparing with local sources. |
| Tag | A reusable label assigned to snapshots for organization and filtering. |
| Custom data | Additional user-defined metadata fields on a snapshot. |
| Script | A saved automation definition made from triggers, nodes, and reusable commands. |
| Node | One trigger, input, or action in a script flow. |
| Trigger | The manual or application event that starts a script. |
| Command | Reusable shell text and execution settings referenced by a Run command node. |
| Variable | A named text, number, or path value supplied to commands. |
| Repository | A local or remote source of versioned script templates. |
| MCP | Model Context Protocol, used by authorized clients to call Snappy's catalogue tools. |
| Endpoint | The local HTTP address that accepts MCP requests, ending in `/mcp`. |
| Client token | A bearer credential that authorizes one MCP client. |

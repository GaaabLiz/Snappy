# Configure MCP, history, and application information

## Settings → MCP

- **Enable MCP server** is off by default. When enabled, authenticated clients can read the active catalogue.
- **MCP port** defaults to 8765. The accepted range is 1024–65535. The displayed endpoint uses `http://127.0.0.1:<port>/mcp`.
- **Concurrent MCP searches** defaults to 1; choices are 1, 2, 3, and 4. Extra searches are rejected while every slot is busy.
- **MCP client access** creates or revokes bearer tokens. Reusing a client name replaces its token. Snappy shows a new token once.
- **MCP request history → Clear history** deletes all recorded MCP requests.

Treat tokens as credentials. A client with a token can invoke the server's tools; the `install_snapshot` tool can write to associated local folders.

For a first client, enable the server, keep the default port unless another service already uses it, create a named token, and copy it directly into the client's protected configuration. Revoke that name when the client is retired; creating a token again with the same name replaces the previous credential. Increase **Concurrent MCP searches** from 1 only when clients make overlapping searches and the machine has capacity. Clearing request history does not revoke tokens.

## Settings → History

**Clear action history** permanently deletes all recorded application actions after confirmation. It does not clear script execution history or MCP request history.

## Settings → Information

- **About Snappy** opens application information and shows the installed version.
- **Check for updates automatically** is on by default and checks GitHub Releases daily, downloading an available update.
- **Check now** starts a manual update check. If an update is downloaded, installation runs when Snappy closes.

Update checks need a network connection. See [update steps](../updates/update-app.md).

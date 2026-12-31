# Configure search, scripts, and favorites

## Settings → Search

- **Search file extensions** defines the extension filters offered on Search. Default: `.txt`, `.log`, `.ini`, `.json`, and `.xml`.
- **Hide snapshots with no results** is off by default; when enabled, saved search results omit snapshots with zero matches.
- **Include hidden items** is off by default; when enabled, catalogue searches include hidden files and folders.
- **Maximum results per snapshot** defaults to 1,000; choices are 100, 500, 1,000, 2,500, 5,000, and 10,000.
- **Regex timeout** defaults to 0.1 seconds per regular-expression match call; choices are 0.05, 0.1, 0.25, 0.5, 1, and 2 seconds.
- **Maximum search duration** defaults to 300 seconds; choices are 30, 60, 120, 300, 600, and 900 seconds. Snappy keeps results found before the limit.
- **Clear search history** permanently removes saved searches and their local result files.

Select **Add extension**, enter a distinct value such as `.py`, and confirm. Select an existing extension and remove it to stop offering that filter. This list changes the extension choices; it does not change whether Search looks in filenames or file contents.

For example, turn on **Include hidden items** for a search that must inspect dotfiles, and set **Hide snapshots with no results** when reopening a saved query that should show only matching snapshots. Lower **Maximum results per snapshot** to keep result sets smaller; raise **Maximum search duration** only when a large catalogue needs more time. A regex timeout applies per regex match, while maximum duration limits the whole search.

## Settings → Scripts

- **Shell settings** manages available shell profiles. Profiles determine the shell and executable used by commands.
- **Git executable** is empty by default, which means Snappy discovers Git on `PATH`. Use **Choose executable** to select another executable or **Use PATH** to reset it.
- **Default working directory for new scripts** is automatic per execution by default. The setting affects new scripts; existing scripts keep their configured directory.
- **Script execution workers** defaults to 4; choices are 1, 2, 3, 4, 6, or 8. Fewer workers reduce peak memory but may delay queued commands.
- **Automatic event workers** defaults to Automatic (stored as 0); choices are Automatic, 1, 2, 3, 4, 6, and 8.
- **Notify when automatic scripts succeed** is on by default. Errors and warnings are shown regardless.
- **Closing an active terminal** defaults to Ask and stop execution; Keep execution running is also available.
- **Keep script logs** defaults to Forever (0); choices are Forever, 30 days, 90 days, and 1 year.
- **Keep execution directories** defaults to 30 days; choices are 7, 30, 90, or 365 days.
- **Script text size** defaults to 15 pt; choices are 10, 11, 12, 13, 14, 15, 16, 18, 20, 22, and 24 pt.

The **Shell settings** card lists discovered or previously added profiles. Choose **Add shell**, enter a name, select an executable file, and choose its family: POSIX shell (`sh`, Bash, Zsh, or Fish), PowerShell, or Command Prompt. The executable path must be absolute and point to an executable file. Removing a profile only removes it from Snappy; it does not uninstall the shell. Snappy will not rediscover a removed executable automatically.

For example, point **Default working directory for new scripts** at a project folder to use it for newly created definitions, or leave it automatic so each run gets its own directory. Keep execution workers at 4 for the default balance; reduce the count if concurrent commands compete for resources. The automatic event-worker value **Automatic** delegates to Snappy's concurrency choice.

## Settings → Favorites

Starred folders, files, executables, and service identifiers start empty. Use **Add folder**, **Add file**, **Choose an executable**, or **Add service** to save an item; select a saved row and remove it to stop offering that favorite. A service favorite uses a Windows service name, macOS launchd label, or Linux systemd unit. Favorites make paths or services easier to select; adding one does not run or back up the item.

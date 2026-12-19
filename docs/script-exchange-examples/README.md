# Script exchange examples

These files are examples of the JSON users can export from Scripts. They use
the same serializer as the application and are safe to inspect: command text is
data and is not run when a file is opened.

| File | Export choice |
| --- | --- |
| `script-only.json` | Script without its command or variable definitions |
| `script-with-dependencies.json` | Script with the command and variable definitions it needs |
| `command-only.json` | Command without variable definitions |
| `command-with-variables.json` | Command with its variable definitions |
| `variable-values-omitted.json` | Variable definition with current value and history omitted |
| `variable-values-selected.json` | Variable definition with current value and one selected history entry |

Values are omitted by default. The last example is the explicit sharing choice
for including them. All paths and command names are illustrative.

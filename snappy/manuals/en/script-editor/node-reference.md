# Script node reference

Each node has a stable ID, display name, and optional description. Triggers decide when a run starts; actions run in order. Connect compatible outputs to later input fields, or enter a value directly.

## File targets

For actions that edit files, **Location** offers three choices: **Local file**, with an absolute path and a file picker; **Working directory**, with a path relative to the run directory; or **Snapshot folder**, with a path relative to a selected association. For an association, choose an **Association source** and an **Associated folder ID**. **Configured snapshot** also requires catalogue and snapshot IDs; use it to fix the source in the script. **Snapshot from trigger** takes the catalogue and snapshot from an automatic event and requires an event whose snapshot is still available. **Installation** uses the local folder recorded for a just-installed snapshot and requires an automatic **Snapshot installed** trigger. The action fails if the event, snapshot, folder, or local mapping is no longer available.

The editor validates required fields, file targets, command references, and data links before a script is saved. Validation cannot prove that a file, destination, permission, or snapshot will still be available at run time. A failed action is recorded with its node name and error. Under **Error handling**, **Stop after the first error** is selected by default; choose **Continue after an error** to let later actions run after a failure.

## Triggers and input

### Manual trigger

Choose **Play** in Scripts to start the run. It has no extra fields, input ports, or output ports. Example: add one Manual trigger followed by a Show alert action to test a new flow.

### Automatic trigger

Select **Snapshot installed**, **Snapshot created**, **Snapshot modified**, **Snapshot deleted**, **Snapshot duplicated**, **Local folders updated**, **Manual backup created**, or **Manual backup deleted**. Choose **All catalogues** or one selected catalogue, then optionally filter by snapshot IDs or tags. Snapshot-ID filters require a selected catalogue. If several tags are listed, an event snapshot matches when it has at least one of them. The trigger has no data ports. Example: run a script after a snapshot is installed and limit it to one selected snapshot.

### Input

Choose **String**, **Number**, **Path**, **Snapshot**, or **Boolean**, and set optional prompt text. If the prompt is empty, Snappy uses the node name. A run asks for a value; the node exposes one `value` output with the selected type. A path must be absolute. A number must be finite. Snapshot input offers snapshots from the current catalogues; if none exist, the run cannot supply that value. Example: ask for a project directory and link its Path output to a file action.

## File and catalogue actions

### Replace text

Select a target file, a non-empty literal **Find** value, and **Replacement** text. The action replaces one exact occurrence and publishes the file safely. Outputs are `path` (Path) and `changed` (Boolean). Example: update one known version string in a disposable text file. The action fails when the target is invalid, text contains a NUL character, the source is too large, or the requested literal cannot be replaced.

### Replace regex

Select a target, a valid regular-expression **Pattern**, replacement text, and **Replace first match only** (on by default). When this option is off, all matches are replaced. Outputs are `path` (Path) and `changed` (Boolean). Example: replace the first matching build number while leaving later matches untouched. Invalid patterns, unsupported replacement syntax, timeouts, oversized files, or unsafe targets fail the action.

### Set INI

Select an `.ini` target, an existing section and key, and the new text value. Outputs are `path` (Path) and `changed` (Boolean). Example: set an existing `[Display]` key named `Scale`. The action fails if the target is not an INI file or the requested entry cannot be updated.

### Set JSON

Select a `.json` target, an existing root property, and a JSON value. Text, number, and Boolean values keep their JSON types. Outputs are `path` (Path) and `changed` (Boolean). Example: set the root property `enabled` to the Boolean `true`. The action fails for a non-JSON target, invalid JSON, a missing property, or a non-finite numeric value.

### Create backup

Choose **Specific snapshot**, **Snapshot from the trigger**, or **Local folder**. For a snapshot source, **Backup type** selects **Snapshot** or **Local folders**; a specific snapshot requires catalogue and snapshot IDs. The trigger source requires an automatic event that supplies a snapshot. For **Local folder**, choose the source directory and archive destination. The `snapshot` input accepts a compatible Snapshot value; the action exposes `archive` (Path). **Include previous Snappy versions** is available only for local-folder backups and is off by default. Example: back up the snapshot associated with an event before running another action. Missing snapshots, unavailable folders, invalid destinations, or archive errors fail the action.

### Replace local entry

Choose a source directory, a relative file or folder path within it, and an absolute destination path. The destination entry is replaced as a whole; unrelated entries beside it are kept. There are no data ports. Example: copy `settings/app.ini` from a prepared source tree to a selected full destination path. Missing or changing sources, unsafe paths, protected destinations, or copy errors fail the action.

### ZIP extraction

Choose an archive and extract to the run directory or a custom absolute folder. **Replace contents** controls whether existing top-level entries may be replaced; it is off by default. The node exposes `directory` (Path). Example: extract a prepared archive into a dedicated working folder with **Replace contents** off. Snappy rejects missing or invalid archives, protected/system destinations, unsafe entries, and conflicts when replacement is off.

### Install snapshot

Select a catalogue and snapshot ID. This node calls Snappy's shared installation workflow and asks for its normal in-app confirmation. It has no data ports. Example: install a chosen snapshot after checking its associations. The selected catalogue or snapshot must still be available; the confirmation and destination checks still apply.

### Run command

Select a reusable command definition by ID. The command supplies its shell profile and executable, text, variables to pass, timeout, output encoding, shell startup, and execution mode. Outputs are `output` (String) and `exit_code` (Number). Example: run a command that prints a status line and link `output` to a later Show alert message. A missing command or variable, unavailable shell or executable, timeout, cancellation, or non-zero exit can fail the action according to command and script settings. See [reusable commands and variables](../commands/commands-and-variables.md) for command defaults and configuration steps.

### Show alert

Enter a message or link compatible prior outputs into its `message` field. The action displays the text in Snappy and has no output ports. Example: show the result from a Run command node. An empty unlinked message is invalid.

## Output ports

| Node | Output | Type |
|---|---|---|
| Input | `value` | Selected input type |
| Replace text, Replace regex, Set INI, Set JSON | `path`, `changed` | Path, Boolean |
| Create backup | `archive` | Path |
| ZIP extraction | `directory` | Path |
| Run command | `output`, `exit_code` | String, Number |

Other nodes have no data output. A link must point from an earlier node to a later node and its type must be compatible with the receiving field. See [editing and validating a flow](canvas-and-validation.md) and [running a script](../execution/run-and-diagnose.md).

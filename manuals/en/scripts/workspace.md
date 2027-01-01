# Manage scripts in the workspace

The **Scripts** page manages local script definitions, commands, triggers, and executions. Scripts are stored separately from snapshot data. A script definition describes actions; running it can change files, create backups, install snapshots, or run shell commands depending on the nodes and settings you configured.

## Create or edit a script

1. Open **Scripts** and create a local script or select an existing one.
2. Give it a distinct name and choose its icon and color if offered.
3. Add a trigger and actions in the visual editor. Save only after reviewing the node configuration and validation messages.
4. Use **Play** to run a manual trigger after checking any inputs and destinations.

Automatic triggers can respond to supported snapshot and backup events. They can be scoped to all catalogues or one catalogue and filtered by snapshot IDs or tags. An event trigger may run without a person present, so review every effect before enabling it.

## Script options

In the script inspector, **Script name** is required. **Description** and **Notes** are optional: use the description for the short purpose shown with the script, and notes for information that should stay with its definition. Under **Appearance**, **Automatic** chooses the icon from the first action and the color from the automatic trigger. You can instead choose one of the named icons (Script, Play, Backup, Terminal, File, Folder, Settings, Clock, plus the other Fluent icons in the list) and one of the colors Automatic, Teal, Blue, Purple, Amber, Green, Rose, Red, Indigo, Cyan, Slate, Orange, Lime, Plum, or Brown. The preview shows the selected identity.

Under **Execution**, **Automatic starts** is **Disabled** by default. Enable it only after checking the automatic triggers and their effects. This does not disable a manual run with **Play**. **Working directory** offers **Automatic folder**, which gives each run its own managed directory, or **Manual folder**, where **Choose folder** selects an existing directory. New scripts use the general default in **Settings → Scripts**. **Error handling** offers **Continue after an error** and **Stop after the first error**; the latter is the default and prevents later actions from running after a failed action.

For example, test a file-changing script with automatic starts disabled, automatic folder selected, and **Stop after the first error**. Run its manual trigger with **Play**, inspect the result in **History**, and enable automatic starts only after the output and destinations are correct.

Use the page's run status and **History** to inspect execution outcomes. If a definition is unavailable or invalid, correct its reported dependency or validation issue before running it. See [the editor and node reference](../script-editor/canvas-and-validation.md) and [execution guide](../execution/run-and-diagnose.md).

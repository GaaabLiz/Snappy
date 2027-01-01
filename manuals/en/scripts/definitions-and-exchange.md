# Import and export script definitions

Script definitions can be exchanged independently from snapshot files. The exchange workflow prepares the selected definitions, reports dependency requirements, and lets you decide whether previous variable values are included.

1. Open the script definitions manager from **Scripts**.
2. Select the script, command, or variable definition to export.
3. Review the dependency and value options shown by the exchange dialog.
4. Save the generated definition file to a location you can identify later.
5. On the destination Snappy installation, use the import action and review conflicts or missing dependencies before applying it.

Variable values can contain local paths or project-specific information. Exclude previous values when the receiving user should not receive them. Imported definitions do not make a local file, shell, executable, catalogue, or repository available; configure those resources on the destination system.

Keep a copy of the previous definition before replacing an in-use item. If import reports a revision or dependency conflict, inspect the named definition and resolve the conflict in the manager instead of repeatedly importing the same file.

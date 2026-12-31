# Edit a script on the canvas

The visual editor represents a script as nodes with ordered actions and optional data links. Triggers describe when a run starts. Actions perform steps. Input nodes request typed values during a manual run or receive values from linked outputs.

## Build and save a flow

1. Open a script in the visual editor and use **Add a node** to choose a trigger, input, or action.
2. Select a node to edit its properties in the inspector. Use stable IDs to distinguish nodes that have the same display name.
3. Connect an output to a compatible input when a value should come from an earlier node. The editor lists compatible previous nodes; a value without a link can be entered directly where that field allows it.
4. Pan and zoom the canvas to inspect a larger flow. Keep the start trigger and the intended action order clear.
5. Review the issue count in the editor. Resolve validation errors, then save the definition.

A script with a missing command, invalid field, missing dependency, or incompatible link may not run. Validation checks the definition; it does not prove that a path exists or that the current user has permission to write there. Test a new automation with disposable data and check its result before using it on important files.

The complete list of supported actions and their field behavior is in the [node reference](node-reference.md).

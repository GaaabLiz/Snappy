# Run a script and inspect its result

Use **Play** in Scripts to start a script with a manual trigger. Automatic triggers start when their configured application event and catalogue or snapshot filters match.

## Manual run

1. Open the intended script and review its trigger, node inputs, command references, and write destinations.
2. Choose **Play**. Enter values requested by Input nodes when prompted.
3. Watch the execution state and output. A script may pause for user input, show an alert, or open an interactive terminal according to its nodes.
4. When it finishes, open **Scripts → History** to inspect its status and recorded output.

## Stop or recover

Use the execution controls to cancel an active run. A command process may take time to stop while Snappy waits for its configured cancellation grace period. The terminal-close setting controls whether closing an active terminal stops or keeps the execution. Check this setting before relying on a terminal window to cancel work.

When a run fails, use the first reported node or command error to identify the failing step. Check that the referenced command, executable, shell, source file, destination, snapshot, or permission still exists. Do not restart a script that makes changes until you have checked which earlier nodes completed. Use application backups or your own recovery copy if needed.

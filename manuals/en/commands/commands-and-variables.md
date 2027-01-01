# Reuse commands and variables

Commands hold reusable shell text and execution settings. Variables hold named values that commands can receive. A command can be referenced by multiple **Run command** nodes, so a change to that command can affect more than one script.

## Configure a command

1. Open the command manager from **Scripts** and choose **New command** or edit a command card.
2. Enter the required **Name** and **Command**, choose a configured **Shell** profile (which supplies the executable), and optionally add a **Description**.
3. Add keys under **Variables to pass**. Choose an existing variable or create one; only listed keys are passed to this command.
4. Choose **Execution mode**: **In background** is the default and captures command output; **Interactive terminal** runs it in a terminal.
5. Keep **Shell startup** (**Load the shell profile**) off by default. Turn it on only when the selected shell supports loading its startup files; otherwise the control is disabled.
6. Leave **Output encoding** empty for automatic decoding or enter a supported encoding name. **Timeout (seconds)** defaults to 60 and accepts 1 through 86,400.
7. Save the command, then review every script that references it. A command change affects all those scripts.

The Run command node stores a command ID, not a private copy of command text. If the ID is missing, validation reports the dependency.

## Use command variables

Variable keys are unique and must start with a letter or underscore; the remaining characters can be letters, numbers, or underscores. Types are **String**, **Number**, and **Path**. A local variable needs a current value. A shared definition can omit it with **Include current value in repository** turned off. When editing a local value or type, compatible previous values can be picked from its history. A path variable's file or folder does not have to exist when it is defined; the action using it validates the target.

The **Variables to pass** list controls which defined variables reach a command. In the command editor, right-click the command field and choose **Insert variable** to browse Snappy and system environment variables. The picker inserts the reference syntax for the selected shell. Snappy variables are exposed as `SNAPPY_VAR_<key>`; use the picker when switching shell families, since POSIX, Fish, PowerShell, and Command Prompt use different reference syntax.

For example, create a Path variable `PROJECT_DIR`, add it under **Variables to pass**, then use **Insert variable** in the command field. On a POSIX shell, the inserted reference is `${SNAPPY_VAR_PROJECT_DIR}`; a simple command can print it as `printf '%s\n' "${SNAPPY_VAR_PROJECT_DIR}"`. Keep the script's working directory and command timeout in mind when the command reads or writes files.

## Configure a variable

Review values before exporting definitions. A path or token-like value may be specific to your machine or account. Keep secrets out of command text and shared files unless the repository and recipient are explicitly trusted.

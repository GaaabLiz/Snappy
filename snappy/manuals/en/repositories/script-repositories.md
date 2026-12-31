# Use script repositories

Script repositories provide versioned script templates. A repository can be local or connected to a remote source. Snappy uses Git when repository operations require it; the Git executable can be selected in **Settings → Scripts → External tools**, or discovered from `PATH`.

1. Open the repository manager from **Scripts**.
2. Add or select a repository and inspect its available templates.
3. Review the repository identity, template revision, and dependencies before importing or updating a script.
4. Keep local edits and recovery copies in mind before replacing a definition from a newer revision.

An empty remote repository can be initialized with `repo.json` by the repository workflow. A repository's availability does not guarantee that its scripts' local paths, commands, or dependencies exist on your machine. Check the imported definition in the editor before running it.

If Git is unavailable, choose the executable in Settings or restore **Use PATH** after installing Git. For an authentication or network failure, confirm remote access separately and retry after the repository service is reachable.

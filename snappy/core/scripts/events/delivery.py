"""Admit selected runs only while the stored trigger is still enabled."""


def admit_runs(store, runs, start):
    """Keep the definition lock until the execution owner registers the run."""
    failures = []
    for prepared in runs:
        run = prepared.execution
        try:
            # Keep the definition lock until the owner registers
            # the run. A concurrent disable therefore linearizes before or
            # after admission, while lock waiting stays off the UI thread.
            with store.automatic_start_allowed(run.script) as allowed:
                if allowed:
                    start(prepared)
        except Exception as error:
            failures.append((run.script.id, run.trigger_id, error))
    return failures

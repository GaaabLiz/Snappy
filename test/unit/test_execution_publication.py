from datetime import UTC, datetime
from uuid import uuid4

from pylizlib.core.os.filesystem.text_replacement import replace_text_files

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_publication import ExecutionPublications


def test_pending_publication_is_identified_from_retained_file(tmp_path):
    now = datetime.now(UTC)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution)
    journal = ExecutionPublications(history)
    path = tmp_path / "file.txt"
    path.write_text("old")
    observed = []

    def before(intent):
        journal.begin(execution.id, "node", intent)
        observed.append(journal.records(execution.id)[0].state)

    try:
        changes = replace_text_files([path], lambda _: "new", max_size=100, before_publish=before)
        assert observed == ["not_published"]
        record = journal.records(execution.id)[0]
        assert record.state == "published"
        assert record.recovery_path == changes[0].recovery_path
        assert record.recovery_path.read_text() == "old"
        journal.finish(execution.id, "node", "published")
        assert journal.records(execution.id)[0].state == "published"
    finally:
        lease.close()


def test_forced_exit_before_and_after_atomic_exchange(tmp_path):
    import subprocess
    import sys
    import textwrap

    program = textwrap.dedent("""
        import os, sys
        from datetime import UTC, datetime
        from pathlib import Path
        from uuid import uuid4
        from pylizlib.core.os.filesystem import text_replacement as replacement
        from snappy.domain import script_definitions as d
        from snappy.model.script_management.execution_history import ExecutionHistory
        from snappy.model.script_management.execution_publication import ExecutionPublications

        root, phase = Path(sys.argv[1]), sys.argv[2]
        now = datetime.now(UTC)
        script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
        execution = d.Execution(uuid4().hex, script, "play", now)
        history = ExecutionHistory(root / "history.sqlite")
        lease = history.begin(execution)
        journal = ExecutionPublications(history)
        target = root / "file.txt"
        target.write_text("old")
        exchange = replacement.exchange_file
        def crash_after_exchange(*args):
            exchange(*args)
            os._exit(73)
        def before(intent):
            journal.begin(execution.id, "node", intent)
            if phase == "before":
                os._exit(73)
        if phase == "after":
            replacement.exchange_file = crash_after_exchange
        replacement.replace_text_files(
            [target], lambda _: "new", max_size=100, before_publish=before
        )
    """)
    for phase, expected in (("before", "not_published"), ("after", "published")):
        root = tmp_path / phase
        root.mkdir()
        result = subprocess.run([sys.executable, "-c", program, str(root), phase], timeout=15)
        assert result.returncode == 73
        history = ExecutionHistory(root / "history.sqlite")
        entry = history.entries()[0]
        assert history.recover_interrupted() == ()
        journal = ExecutionPublications(history)
        record = journal.records(entry.id)[0]
        assert record.state == expected
        with history._connect() as connection:
            assert connection.execute(
                "SELECT state FROM script_publications WHERE run_id = ?", (entry.id,)
            ).fetchone() == (expected,)
        journal.acknowledge(entry.id, "node")
        assert not journal.has_unresolved(entry.id)
        assert (root / "file.txt").read_text() == ("old" if phase == "before" else "new")
        if phase == "after":
            assert record.recovery_path.read_text() == "old"


def test_recovery_record_requires_review_before_cleanup(tmp_path):
    now = datetime.now(UTC)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution)
    journal = ExecutionPublications(history)
    target = tmp_path / "file.txt"
    target.write_text("old")
    try:
        replace_text_files(
            [target],
            lambda _: "new",
            max_size=100,
            before_publish=lambda intent: journal.begin(execution.id, "node", intent),
        )
        assert journal.has_unresolved(execution.id)
        journal.finish(execution.id, "node", "published")
        lease.finish(
            d.Execution(execution.id, script, "play", now, status=d.ExecutionStatus.SUCCEEDED)
        )
        journal.acknowledge(execution.id, "node")
        assert not journal.has_unresolved(execution.id)
        assert journal.records(execution.id)[0].recovery_path.read_text() == "old"
    finally:
        lease.close()

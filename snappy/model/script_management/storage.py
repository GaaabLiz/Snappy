"""Persist local script definitions and keep an execution history."""

import codecs
import json
import os
import re
import sqlite3
import stat
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from tempfile import NamedTemporaryFile

from loguru import logger
from pylizlib.core.log.run_logs import RunLogStore
from PySide6.QtCore import QLockFile

from snappy.application.app import HISTORY_DATABASE_FILENAME, LOGS_FOLDER_NAME
from snappy.application.i18n import tr
from snappy.domain.scripts import (
    LIVE_SNAPSHOT_TRIGGERS,
    Command,
    CreateBackup,
    IniReplacement,
    JsonReplacement,
    LiteralReplacement,
    RegexReplacement,
    ReplaceLocation,
    ReplacementRule,
    ReplaceText,
    RunCommands,
    RunRecord,
    Script,
    ScriptAction,
    ScriptConfiguration,
    Shell,
    Trigger,
    Variable,
)
from snappy.model.script_management.replacement_rules import validate_replacement

_ACTION_TYPES: dict[str, type[ScriptAction]] = {
    "replace_text": ReplaceText,
    "create_backup": CreateBackup,
    "run_commands": RunCommands,
}


_REPLACEMENT_TYPES: dict[str, type[ReplacementRule]] = {
    "literal": LiteralReplacement,
    "regex": RegexReplacement,
    "ini": IniReplacement,
    "json": JsonReplacement,
}


def relative_file_path(path: str) -> PurePosixPath:
    relative = PurePosixPath(path)
    if (
        relative.as_posix() != path
        or path == "."
        or relative.is_absolute()
        or ".." in relative.parts
        or "\\" in path
        or ":" in path
        or "\x00" in path
    ):
        raise ValueError(tr("Enter a relative path inside the associated folder."))
    return relative


def _unique(values: list[str]) -> bool:
    return all(values) and len(values) == len(set(values))


class _ConfigurationValidator:
    def __init__(self, config: ScriptConfiguration):
        self.config = config
        self.variable_keys = {item.key for item in config.variables}
        self.command_ids = {item.id for item in config.commands}

    def validate(self) -> None:
        config = self.config
        if not _unique([item.key for item in config.variables]) or not _unique(
            [item.id for item in config.commands]
        ):
            raise ValueError(tr("Variables and commands must have unique identifiers."))
        if not _unique([item.id for item in config.scripts]):
            raise ValueError(tr("Scripts must have unique identifiers."))
        for variable in config.variables:
            self._validate_variable(variable)
        for command in config.commands:
            self._validate_command(command)
        for script in config.scripts:
            self._validate_script(script)

    @staticmethod
    def _validate_variable(variable: Variable) -> None:
        if not re.fullmatch(r"[A-Z_][A-Z_0-9]*", variable.key) or "\x00" in variable.value:
            raise ValueError(
                tr("Use uppercase letters, digits and underscores for variable names.")
            )

    def _validate_command(self, command: Command) -> None:
        executable = Path(command.executable)
        if (
            not command.name.strip()
            or not command.text.strip()
            or not (executable.is_absolute() or PureWindowsPath(executable).is_absolute())
            or command.timeout_seconds < 1
        ):
            raise ValueError(tr("Enter a command, an absolute shell path and a positive timeout."))
        if not isinstance(command.interactive, bool):
            raise ValueError(tr("Invalid command execution mode."))
        if not isinstance(command.load_profile, bool):
            raise ValueError(tr("Invalid shell profile option."))
        if command.output_encoding:
            try:
                b"".decode(command.output_encoding)
                codecs.getincrementaldecoder(command.output_encoding)
            except (LookupError, TypeError) as error:
                raise ValueError(tr("Enter a valid text encoding.")) from error
        if set(command.variables) - self.variable_keys:
            raise ValueError(tr("A command uses a variable that does not exist."))

    def _validate_script(self, script: Script) -> None:
        if not script.name.strip():
            raise ValueError(tr("Enter a script name."))
        action = script.action
        if isinstance(action, RunCommands):
            self._validate_sequence(action, script.trigger)
        elif isinstance(action, ReplaceText):
            self._validate_replacement(action, script)
        elif not action.snapshot_id and script.trigger not in LIVE_SNAPSHOT_TRIGGERS:
            raise ValueError(tr("Choose a snapshot to back up."))

    def _validate_sequence(self, action: RunCommands, trigger: Trigger | None) -> None:
        if trigger is not None:
            raise ValueError(tr("Shell scripts can only run manually."))
        if not action.command_ids or set(action.command_ids) - self.command_ids:
            raise ValueError(tr("Select at least one existing command."))
        if action.working_directory and not Path(action.working_directory).is_absolute():
            raise ValueError(tr("Enter an absolute working directory."))

    @staticmethod
    def _validate_replacement(action: ReplaceText, script: Script) -> None:
        if not action.path:
            raise ValueError(tr("Choose a file for the replacement."))
        validate_replacement(action)
        if action.location == ReplaceLocation.LOCAL:
            if not Path(action.path).is_absolute():
                raise ValueError(tr("Enter an absolute file path."))
            return
        relative_file_path(action.path)
        if action.location == ReplaceLocation.TRIGGER:
            if script.trigger != Trigger.SNAPSHOT_INSTALLED:
                raise ValueError(tr("Choose the snapshot installed trigger."))
        elif not action.snapshot_id or not script.catalogue_path:
            raise ValueError(tr("Choose a snapshot."))


def validate_configuration(config: ScriptConfiguration) -> None:
    _ConfigurationValidator(config).validate()


class _ConfigurationCodec:
    @staticmethod
    def _decode_action(data: dict, version: int) -> ScriptAction:
        action = dict(data)
        action_type = _ACTION_TYPES[action.pop("type")]
        if action_type is RunCommands:
            action["command_ids"] = tuple(action["command_ids"])
        elif action_type is ReplaceText:
            if version == 1:
                action["rule"] = LiteralReplacement(action.pop("find"), action.pop("replacement"))
            else:
                rule = dict(action["rule"])
                action["rule"] = _REPLACEMENT_TYPES[rule.pop("type")](**rule)
            if "location" in action:
                action["location"] = ReplaceLocation(action["location"])
            elif action.get("folder_id"):
                # Older scripts use the destination confirmed by installation.
                action["location"] = ReplaceLocation.TRIGGER
        return action_type(**action)

    @classmethod
    def _decode_script(cls, data: dict, version: int) -> Script:
        record = dict(data)
        record["action"] = cls._decode_action(record["action"], version)
        record["trigger"] = Trigger(record["trigger"]) if record["trigger"] else None
        for field in ("snapshot_ids", "snapshot_tags"):
            record[field] = tuple(record.get(field, ()))
        return Script(**record)

    @staticmethod
    def _decode_command(record: dict) -> Command:
        return Command(
            record["id"],
            record["name"],
            Shell(record["shell"]),
            record["executable"],
            record["text"],
            tuple(record["variables"]),
            record["timeout_seconds"],
            record.get("output_encoding", ""),
            record.get("load_profile", False),
            record.get("interactive", False),
        )

    @classmethod
    def decode(cls, data: dict) -> ScriptConfiguration:
        version = data.get("version")
        if version not in (1, 2):
            raise ValueError(tr("Unsupported script configuration version."))
        scripts = tuple(cls._decode_script(record, version) for record in data["scripts"])
        config = ScriptConfiguration(
            tuple(Variable(**record) for record in data["variables"]),
            tuple(cls._decode_command(record) for record in data["commands"]),
            scripts,
        )
        validate_configuration(config)
        return config

    @staticmethod
    def encode(config: ScriptConfiguration) -> dict:
        data = asdict(config)
        action_names = {model: key for key, model in _ACTION_TYPES.items()}
        rule_names = {model: key for key, model in _REPLACEMENT_TYPES.items()}
        for record, script in zip(data["scripts"], config.scripts, strict=True):
            record["action"]["type"] = action_names[type(script.action)]
            if isinstance(script.action, ReplaceText):
                record["action"]["rule"]["type"] = rule_names[type(script.action.rule)]
        return {"version": 2, **data}


def decode_configuration(data: dict) -> ScriptConfiguration:
    return _ConfigurationCodec.decode(data)


def encode_configuration(config: ScriptConfiguration) -> dict:
    return _ConfigurationCodec.encode(config)


class ScriptStore:
    """Access local script definitions and their execution history."""

    def __init__(self, path: Path):
        self.path = path
        self.config_path = path / "scripts.json"
        self._runs = _ExecutionHistory(path)

    def load(self) -> ScriptConfiguration:
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return ScriptConfiguration()
        config = decode_configuration(data)
        logger.debug(
            "Script configuration loaded scripts={} commands={} variables={}",
            len(config.scripts),
            len(config.commands),
            len(config.variables),
        )
        return config

    def save(self, config: ScriptConfiguration, *, expected: ScriptConfiguration) -> None:
        validate_configuration(config)
        self.path.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(self.path / "scripts.lock"))
        if not lock.tryLock(0):
            raise ValueError(tr("The script configuration is being saved by another instance."))
        temporary = None
        try:
            if self.load() != expected:
                raise ValueError(tr("The script configuration changed. Reload it and try again."))
            with NamedTemporaryFile(
                dir=self.path, mode="w", encoding="utf-8", delete=False
            ) as file:
                temporary = Path(file.name)
                json.dump(encode_configuration(config), file, ensure_ascii=False, indent=2)
                file.write("\n")
            temporary.replace(self.config_path)
            logger.info(
                "Script configuration saved scripts={} commands={} variables={}",
                len(config.scripts),
                len(config.commands),
                len(config.variables),
            )
        finally:
            lock.unlock()
            if temporary:
                temporary.unlink(missing_ok=True)

    def record(self, run: RunRecord) -> None:
        self._runs.record(run)

    def expire_logs(self, retention_days: int) -> None:
        self._runs.expire_logs(retention_days)

    def history_summaries(self) -> list[tuple[int, RunRecord]]:
        return self._runs.summaries()

    def history_details(self, run_id: int) -> RunRecord | None:
        return self._runs.details(run_id)

    def history(self) -> list[RunRecord]:
        return self._runs.records()


class _ExecutionHistory:
    """Store execution summaries and details in SQLite, and expire attached logs."""

    _COLUMNS = "date, script_name, trigger, duration, success, code, reason"

    def __init__(self, directory: Path):
        self.database = directory / HISTORY_DATABASE_FILENAME
        self.logs = RunLogStore(directory / LOGS_FOLDER_NAME)

    @staticmethod
    def _has_details(db: sqlite3.Connection) -> bool:
        return any(column[1] == "details" for column in db.execute("PRAGMA table_info(runs)"))

    def _protect_database(self, *, create: bool) -> None:
        if os.name != "posix":
            return
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
        if create:
            flags |= os.O_CREAT
        fd = os.open(self.database, flags, 0o600)
        try:
            mode = os.fstat(fd).st_mode
            if not stat.S_ISREG(mode):
                raise ValueError(tr("The script history must be a regular file."))
            if stat.S_IMODE(mode) != 0o600:
                os.fchmod(fd, 0o600)
        finally:
            os.close(fd)

    def _open_writer(self) -> sqlite3.Connection:
        self.database.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        self._protect_database(create=True)
        db = sqlite3.connect(self.database)
        try:
            db.execute(
                "CREATE TABLE IF NOT EXISTS runs (date TEXT, script_name TEXT, trigger TEXT, "
                "duration REAL, success INTEGER, code INTEGER, reason TEXT)"
            )
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not self._has_details(db):
                    logger.debug("Migrating script history details column")
                    db.execute("ALTER TABLE runs ADD COLUMN details TEXT NOT NULL DEFAULT '{}'")
        except sqlite3.Error:
            db.close()
            raise
        return db

    def _open_reader(self) -> sqlite3.Connection | None:
        if not self.database.exists():
            return None
        self._protect_database(create=False)
        db = sqlite3.connect(f"{self.database.absolute().as_uri()}?mode=ro", uri=True)
        try:
            if db.execute("PRAGMA table_info(runs)").fetchone():
                return db
        except sqlite3.Error:
            db.close()
            raise
        db.close()
        return None

    def record(self, run: RunRecord) -> None:
        with closing(self._open_writer()) as db, db:
            db.execute(
                "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run.date,
                    run.script_name,
                    run.trigger,
                    run.duration,
                    run.success,
                    run.code,
                    run.reason,
                    json.dumps(
                        {
                            "script_id": run.script_id,
                            "cancelled": run.cancelled,
                            "log_id": run.log_id,
                            "timezone": run.timezone,
                            "command_count": run.command_count,
                            "shells": run.shells,
                            "command_runs": run.command_runs,
                            "output": run.output,
                            "action": run.action,
                            "catalogue": run.catalogue,
                            "snapshot": run.snapshot,
                            "working_directory": run.working_directory,
                            "commands": run.commands,
                            "target": run.target,
                            "output_truncated": run.output_truncated,
                            "recovery_paths": run.recovery_paths,
                        }
                    ),
                ),
            )

    @staticmethod
    def _decode_run(row: tuple, data: dict) -> RunRecord:
        date, name, trigger, duration, ok, code, reason = row
        return RunRecord(
            date,
            name,
            Trigger(trigger) if trigger else None,
            duration,
            bool(ok),
            code,
            reason,
            output=data.get("output", ""),
            action=data.get("action", ""),
            catalogue=data.get("catalogue", ""),
            snapshot=data.get("snapshot", ""),
            working_directory=data.get("working_directory", ""),
            commands=tuple(data.get("commands", ())),
            target=data.get("target", ""),
            output_truncated=data.get("output_truncated", False),
            recovery_paths=tuple(data.get("recovery_paths", ())),
            script_id=data.get("script_id", ""),
            cancelled=data.get("cancelled", False),
            log_id=data.get("log_id", ""),
            timezone=data.get("timezone", ""),
            command_count=data.get("command_count", 0),
            shells=tuple(data.get("shells", ())),
            command_runs=tuple(map(tuple, data.get("command_runs", ()))),
        )

    def expire_logs(self, retention_days: int) -> None:
        if retention_days <= 0:
            return
        reader = self._open_reader()
        if reader is None:
            return
        cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
        with closing(reader):
            if not self._has_details(reader):
                return
            # Only completed executions have a row. Never sweep live or untracked directories.
            runs = reader.execute(
                """
                SELECT rowid, json_extract(details, '$.log_id')
                FROM runs
                WHERE julianday(date) < julianday(?) AND json_valid(details)
                    AND json_type(details, '$.log_id') = 'text'
                    AND json_extract(details, '$.logs_expired') IS NULL
                """,
                (cutoff.isoformat(),),
            ).fetchall()

        expired = []
        for row_id, log_id in runs:
            try:
                if self.logs.remove(log_id):
                    expired.append((row_id, log_id))
            except OSError:
                logger.warning("Could not remove expired script logs run_id={}", log_id)
        if expired:
            with closing(self._open_writer()) as db, db:
                db.executemany(
                    """
                    UPDATE runs SET details = json_set(
                        json_remove(details, '$.output'), '$.logs_expired', 1
                    )
                    WHERE rowid = ? AND json_extract(details, '$.log_id') = ?
                    """,
                    expired,
                )

    def summaries(self) -> list[tuple[int, RunRecord]]:
        logger.debug("Loading script history summaries")
        db = self._open_reader()
        if db is None:
            return []
        with closing(db):
            has_details = self._has_details(db)
            script_id = (
                "CASE WHEN json_valid(details) THEN json_extract(details, '$.script_id') END"
                if has_details
                else "NULL"
            )
            cancelled = (
                "CASE WHEN json_valid(details) THEN json_extract(details, '$.cancelled') END"
                if has_details
                else "NULL"
            )
            return [
                (
                    row[0],
                    self._decode_run(
                        row[1:8], {"script_id": row[8] or "", "cancelled": bool(row[9])}
                    ),
                )
                for row in db.execute(
                    f"SELECT rowid, {self._COLUMNS}, {script_id}, {cancelled} "
                    "FROM runs ORDER BY rowid DESC"
                )
            ]

    def _records(self, where: str = "", parameters: tuple = ()) -> list[RunRecord]:
        db = self._open_reader()
        if db is None:
            return []
        with closing(db):
            details = "details" if self._has_details(db) else "'{}'"
            rows = db.execute(
                f"SELECT {self._COLUMNS}, {details} FROM runs {where} ORDER BY rowid DESC",
                parameters,
            )
            return [self._decode_run(row[:7], json.loads(row[7])) for row in rows]

    def details(self, run_id: int) -> RunRecord | None:
        logger.debug("Loading script history row_id={}", run_id)
        return next(iter(self._records("WHERE rowid = ?", (run_id,))), None)

    def records(self) -> list[RunRecord]:
        return self._records()

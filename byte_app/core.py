"""Monotonic focus timing and small, crash-resistant local state."""

from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path
import tempfile
import time
import uuid


DEFAULT_SETTINGS = {"focus_minutes": 25, "break_minutes": 5, "theme": "mint", "fps": 10}
HISTORY_LIMIT = 500
# One day below datetime's final UTC day, leaving room for local timezone
# conversion. Invalid timestamps are recovered like other damaged save data.
MAX_TIMESTAMP = 253402214399


class UnsupportedSchemaError(ValueError):
    """A newer Byte owns this file; leave it intact."""


def _number(value, name, low=0, high=10**15):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    if not low <= value <= high or not math.isfinite(value):
        raise ValueError(f"{name} is out of range")
    return value


def _integer(value, name, low=0, high=10**12):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} to {high}")
    return value


def _settings(value):
    if not isinstance(value, dict):
        raise ValueError("settings must be an object")
    result = dict(DEFAULT_SETTINGS)
    result.update(value)
    if set(result) != set(DEFAULT_SETTINGS):
        raise ValueError("unknown setting")
    _integer(result["focus_minutes"], "focus_minutes", 1, 180)
    _integer(result["break_minutes"], "break_minutes", 1, 60)
    _integer(result["fps"], "fps", 5, 20)
    if result["theme"] not in ("mint", "ocean", "amber"):
        raise ValueError("unknown theme")
    return result


def _session(value, active=False):
    if not isinstance(value, dict):
        raise ValueError("session must be an object")
    result = copy.deepcopy(value)
    session_id = result.get("session_id")
    if not isinstance(session_id, str) or not 1 <= len(session_id) <= 128:
        raise ValueError("invalid session_id")
    _number(result.get("started_at"), "started_at", high=MAX_TIMESTAMP)
    planned = _number(result.get("planned_seconds"), "planned_seconds", 0.001, 86400)
    elapsed = _number(result.get("elapsed_seconds"), "elapsed_seconds", 0, planned)
    if active:
        if result.get("kind", "focus") not in ("focus", "break"):
            raise ValueError("invalid timer kind")
        if "paused" in result and type(result["paused"]) is not bool:
            raise ValueError("paused must be a boolean")
    else:
        _number(result.get("ended_at"), "ended_at", high=MAX_TIMESTAMP)
        if type(result.get("completed")) is not bool:
            raise ValueError("completed must be a boolean")
        if result["completed"] and elapsed < planned:
            raise ValueError("completed session must reach its planned duration")
        _integer(result.get("xp_earned"), "xp_earned")
        expected_xp = int(planned // 60) * 10 if result["completed"] else 0
        if result["xp_earned"] != expected_xp:
            raise ValueError("invalid session XP")
        result["xp"] = expected_xp
        result["status"] = "completed" if result["completed"] else "interrupted"
    return result


def _validate(value):
    if not isinstance(value, dict):
        raise ValueError("state must be an object")
    version = value.get("schema_version")
    _integer(version, "schema_version", 1)
    if version > 1:
        raise UnsupportedSchemaError(f"State version {version} needs a newer Byte")
    history = value.get("history")
    if not isinstance(history, list) or len(history) > HISTORY_LIMIT:
        raise ValueError("invalid history")
    records = [_session(record) for record in history]
    ids = [record["session_id"] for record in records]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate history sessions")
    active = value.get("active")
    return {
        "schema_version": 1,
        "settings": _settings(value.get("settings")),
        "history": records,
        "xp": _integer(value.get("xp"), "xp"),
        "active": None if active is None else _session(active, active=True),
    }


def _fresh_state():
    return {"schema_version": 1, "settings": dict(DEFAULT_SETTINGS), "history": [], "xp": 0, "active": None}


class Repository:
    """One JSON state file, one previous-good backup, and atomic saves.

    Session IDs prevent duplicate XP when a completion is retried. History keeps
    the latest 500 sessions; lifetime XP remains after old records are pruned.
    An interrupted checkpoint never earns XP or counts time while Byte is off.
    """

    def __init__(self, path):
        self.path = Path(path)
        self.backup_path = self.path.with_suffix(self.path.suffix + ".bak")
        self.recovery_message = ""
        self._last_saved = None
        self.state = self._load()

    def _read(self, path):
        if path.stat().st_size > 2_000_000:
            raise ValueError("state file is too large")
        return _validate(json.loads(path.read_text(encoding="utf-8")))

    def _load(self):
        if not self.path.exists():
            return _fresh_state()
        try:
            state = self._read(self.path)
        except UnsupportedSchemaError:
            raise
        except (ValueError, UnicodeError, KeyError, TypeError):
            quarantine = self.path.with_name(f"{self.path.name}.corrupt-{time.time_ns()}")
            self.path.replace(quarantine)
            try:
                state = self._read(self.backup_path)
                self.recovery_message = "Recovered previous saved data."
            except UnsupportedSchemaError:
                raise
            except (OSError, ValueError, UnicodeError, KeyError, TypeError):
                state = _fresh_state()
                self.recovery_message = "Damaged save preserved; started fresh."
            self._last_saved = self._encode(state)
            self._atomic_write(self.path, self._last_saved)
            return state
        self._last_saved = self._encode(state)
        return state

    @staticmethod
    def _encode(state):
        return (json.dumps(state, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")

    @staticmethod
    def _atomic_write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
            # Sync directory metadata where the filesystem supports it.
            try:
                directory = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            except OSError:
                pass
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def save(self):
        validated = _validate(self.state)
        data = self._encode(validated)
        if self._last_saved is not None:
            self._atomic_write(self.backup_path, self._last_saved)
        self._atomic_write(self.path, data)
        self._last_saved = data
        self.state = validated

    def update_settings(self, **kwargs):
        settings = dict(self.state["settings"])
        settings.update(kwargs)
        self.state["settings"] = _settings(settings)
        self.save()

    def record_session(self, session_id, started_at, planned_seconds, elapsed_seconds, completed, ended_at=None):
        for record in self.state["history"]:
            if record["session_id"] == session_id:
                if self.state["active"] and self.state["active"]["session_id"] == session_id:
                    self.state["active"] = None
                    self.save()
                return copy.deepcopy(record)
        if type(completed) is not bool:
            raise ValueError("completed must be a boolean")
        _number(planned_seconds, "planned_seconds", 0.001, 86400)
        earned = int(planned_seconds // 60) * 10 if completed else 0
        record = _session({
            "session_id": session_id,
            "started_at": started_at,
            "ended_at": time.time() if ended_at is None else ended_at,
            "planned_seconds": planned_seconds,
            "elapsed_seconds": elapsed_seconds,
            "completed": completed,
            "status": "completed" if completed else "interrupted",
            "xp_earned": earned,
            "xp": earned,
        })
        self.state["history"].append(record)
        self.state["history"] = self.state["history"][-HISTORY_LIMIT:]
        self.state["xp"] += earned
        if self.state["active"] and self.state["active"]["session_id"] == session_id:
            self.state["active"] = None
        self.save()
        return copy.deepcopy(record)

    def checkpoint(self, active):
        self.state["active"] = None if active is None else _session(active, active=True)
        self.save()

    def recover_interrupted(self):
        active = self.state["active"]
        if active is None:
            return None
        if active.get("kind", "focus") == "break":
            self.checkpoint(None)
            return None
        return self.record_session(
            active["session_id"], active["started_at"], active["planned_seconds"],
            active["elapsed_seconds"], False,
        )


class FocusTimer:
    """Clock-independent timer. Only explicit running intervals count."""

    def __init__(self):
        self.phase = "idle"
        self.session_id = ""
        self.started_at = 0
        self.planned_seconds = 0
        self._accumulated = 0
        self._running_since = 0

    def start(self, seconds, now, wall_time=None):
        planned = _number(seconds, "seconds", 0.001, 86400)
        running_since = _number(now, "now")
        started_at = _number(time.time() if wall_time is None else wall_time, "wall_time", high=MAX_TIMESTAMP)
        self.planned_seconds = planned
        self._running_since = running_since
        self.started_at = started_at
        self.session_id = str(uuid.uuid4())
        self._accumulated = 0
        self.phase = "running"

    def elapsed(self, now):
        _number(now, "now")
        running = max(0, now - self._running_since) if self.phase == "running" else 0
        return min(self.planned_seconds, self._accumulated + running)

    def remaining(self, now):
        return max(0, self.planned_seconds - self.elapsed(now))

    def tick(self, now):
        if self.phase == "running" and self.remaining(now) <= 0:
            self._accumulated = self.planned_seconds
            self.phase = "complete"
            return True
        return False

    def pause(self, now):
        if self.phase == "running":
            if not self.tick(now):
                self._accumulated = self.elapsed(now)
                self.phase = "paused"

    def resume(self, now):
        if self.phase == "paused":
            self._running_since = _number(now, "now")
            self.phase = "running"

    def stop(self, now):
        if not self.session_id:
            raise ValueError("no timer has been started")
        self.tick(now)
        elapsed = self.elapsed(now)
        summary = {
            "session_id": self.session_id, "started_at": self.started_at,
            "planned_seconds": self.planned_seconds, "elapsed_seconds": elapsed,
            "completed": self.phase == "complete",
        }
        self._accumulated = elapsed
        self.phase = "idle"
        return summary

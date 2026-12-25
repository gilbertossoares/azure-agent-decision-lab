"""Append-only run persistence with a per-run process lock."""

import fcntl
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

TERMINAL = {"ok", "error", "interrupted"}


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


@contextmanager
def locked_run(directory: Path) -> Iterator[None]:
    with (directory / ".lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another process holds this run's lock.") from None
        yield


def atomic_json(path: Path, data: dict) -> None:
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def read_events(path: Path, *, recover: bool = False) -> Iterator[dict]:
    if not path.exists():
        return
    with path.open("rb+" if recover else "rb") as handle:
        position = 0
        for line in handle:
            if not line.endswith(b"\n"):
                if not recover:
                    raise ValueError("The journal has an interrupted write. Resume it first.")
                handle.truncate(position)
                os.fsync(handle.fileno())
                break
            yield json.loads(line)
            position += len(line)


class Journal:
    def __init__(self, path: Path, *, max_requests: int) -> None:
        self.path = path
        self.max_requests = max_requests
        self.lock = Lock()
        self.requests: dict[str, dict] = {}
        self.groups: dict[str, dict] = {}
        self.attempts = 0
        for event in read_events(path, recover=True):
            self._index(event)

    def _index(self, event: dict) -> None:
        if event["event"] == "group":
            self.groups[event["group_id"]] = event
        else:
            self.requests[event["job_id"]] = event
            if event["status"] == "started":
                self.attempts += 1

    def _append(self, event: dict) -> dict:
        event = {**event, "timestamp_utc": utc_now()}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self._index(event)
        return event

    def record(self, event: dict) -> dict:
        with self.lock:
            return self._append(event)

    def start(self, event: dict) -> None:
        with self.lock:
            if self.attempts >= self.max_requests:
                raise ValueError("The run exhausted its request-attempt limit.")
            self._append({**event, "status": "started"})

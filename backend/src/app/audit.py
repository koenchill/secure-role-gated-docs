"""Audit side-effect: one JSON line per handled request outcome."""

import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

LOCK_TIMEOUT_S = 5.0


class AuditError(Exception):
    """Raised when an audit line cannot be written."""


@contextmanager
def _file_lock(path: Path):
    """Exclusive cross-process lock on a sidecar file (blocks; raises OSError on timeout)."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o640)
    try:
        if os.name == "nt":
            deadline = time.monotonic() + LOCK_TIMEOUT_S
            while True:
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.002)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


class AuditLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def writable(self) -> bool:
        """True if a write would plausibly succeed. Creates nothing."""
        node = self.path
        while not node.exists():
            if node == node.parent:
                return False
            node = node.parent
        if node == self.path:
            return node.is_file() and os.access(node, os.W_OK)
        return node.is_dir() and os.access(node, os.W_OK)

    def write(
        self,
        *,
        request_id: str,
        role: str | None,
        outcome: str,
        result_count: int,
        principal: str | None = None,
    ) -> None:
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "request_id": request_id,
            "principal": principal,  # token label; null when auth is off or unauthenticated
            "role": role,
            "outcome": outcome,
            "result_count": result_count,
        }
        line = (json.dumps(record) + "\n").encode("utf-8")
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                # Thread lock + OS file lock: safe across workers on every OS
                # (O_APPEND alone is not atomic between processes on Windows).
                with _file_lock(self.path.with_name(self.path.name + ".lock")):
                    fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
                    try:
                        os.write(fd, line)
                    finally:
                        os.close(fd)
        except OSError as exc:
            raise AuditError("audit write failed") from exc

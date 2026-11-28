"""Audit side-effect: one JSON line per handled POST /ask."""

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path


class AuditError(Exception):
    """Raised when an audit line cannot be written."""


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
        try:
            line = (json.dumps(record) + "\n").encode("utf-8")
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                # One O_APPEND write per line: safe across multiple worker processes.
                fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
                try:
                    os.write(fd, line)
                finally:
                    os.close(fd)
        except OSError as exc:
            raise AuditError("audit write failed") from exc

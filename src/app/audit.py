"""Audit side-effect: one JSON line per handled POST /ask."""

import json
import threading
from datetime import UTC, datetime
from pathlib import Path


class AuditError(Exception):
    """Raised when an audit line cannot be written."""


class AuditLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def write(self, *, request_id: str, role: str, outcome: str, result_count: int) -> None:
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "request_id": request_id,
            "role": role,
            "outcome": outcome,
            "result_count": result_count,
        }
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record) + "\n")
        except OSError as exc:
            raise AuditError("audit write failed") from exc

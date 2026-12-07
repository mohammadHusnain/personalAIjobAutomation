"""Background runner for long network tasks (discovery, source checks), one at a time."""

from __future__ import annotations

import logging
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

logger = logging.getLogger(__name__)


@dataclass
class TaskState:
    name: str
    status: str = "idle"  # idle | running | done | failed
    started_at: str = ""
    finished_at: str = ""
    result: dict[str, Any] | None = None
    error: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskRunner:
    """Runs at most one task at a time so the per-run request budget is never doubled."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[str, TaskState] = {}

    def snapshot(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {name: asdict(state) for name, state in self._states.items()}

    def running(self) -> str | None:
        with self._lock:
            for name, state in self._states.items():
                if state.status == "running":
                    return name
        return None

    def start(self, name: str, fn: Callable[[], dict[str, Any]]) -> bool:
        """Start fn in a thread. Returns False if any task is already running."""
        with self._lock:
            if any(s.status == "running" for s in self._states.values()):
                return False
            self._states[name] = TaskState(name=name, status="running", started_at=_now())
        threading.Thread(target=self._run, args=(name, fn), daemon=True).start()
        return True

    def _run(self, name: str, fn: Callable[[], dict[str, Any]]) -> None:
        try:
            result = fn()
        except Exception as exc:
            logger.exception("Task %s failed", name)
            with self._lock:
                state = self._states[name]
                state.status, state.error, state.finished_at = "failed", str(exc)[:300], _now()
            return
        with self._lock:
            state = self._states[name]
            state.status, state.result, state.finished_at = "done", result, _now()

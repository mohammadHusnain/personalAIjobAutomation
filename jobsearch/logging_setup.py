"""Structured logging with secret redaction (PRD §5.1 observability, §12.4)."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

SECRET_PATTERNS = re.compile(
    r"(?i)"
    r"(?:api[_-]?key|token|secret|password|authorization|bearer|credential)"
    r"[\s:=]+(?:(?:bearer|basic|token)\s+)?\S+",
)


class SecretRedactionFilter(logging.Filter):
    """Strip anything that looks like a secret before it reaches a handler."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = SECRET_PATTERNS.sub("[REDACTED]", record.msg)
        if record.args:
            cleaned: list[object] = []
            for arg in record.args if isinstance(record.args, tuple) else (record.args,):
                if isinstance(arg, str):
                    cleaned.append(SECRET_PATTERNS.sub("[REDACTED]", arg))
                else:
                    cleaned.append(arg)
            record.args = tuple(cleaned)
        return True


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per log line."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "timestamp": datetime.fromtimestamp(
                record.created, tz=timezone.utc
            ).isoformat(),
            "level": record.levelname,
            "module": record.module,
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[1]:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def setup_logging(logs_dir: str | Path, level: int = logging.INFO) -> None:
    """Configure root logger with file (JSON, rotating) and console handlers."""
    logs_dir = Path(logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(level)

    if root.handlers:
        return

    redact = SecretRedactionFilter()

    file_handler = RotatingFileHandler(
        logs_dir / "jobsearch.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(JsonFormatter())
    file_handler.addFilter(redact)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(
        logging.Formatter("%(levelname)-8s %(name)s: %(message)s")
    )
    console_handler.addFilter(redact)

    root.addHandler(file_handler)
    root.addHandler(console_handler)

"""Tests for logging: secret redaction, JSON formatting, setup."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from jobsearch.logging_setup import (
    JsonFormatter,
    SecretRedactionFilter,
    setup_logging,
)


# ---------------------------------------------------------------------------
# SecretRedactionFilter
# ---------------------------------------------------------------------------

class TestSecretRedactionFilter:
    def _make_record(self, msg: str, args: tuple = ()) -> logging.LogRecord:
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg=msg, args=args, exc_info=None,
        )
        return record

    def test_redacts_api_key(self):
        f = SecretRedactionFilter()
        record = self._make_record("Got api_key=sk-abc123xyz")
        f.filter(record)
        assert "sk-abc123xyz" not in record.msg
        assert "[REDACTED]" in record.msg

    def test_redacts_token(self):
        f = SecretRedactionFilter()
        record = self._make_record("token: bearer_xyz123")
        f.filter(record)
        assert "bearer_xyz123" not in record.msg

    def test_redacts_password(self):
        f = SecretRedactionFilter()
        record = self._make_record("password=supersecret")
        f.filter(record)
        assert "supersecret" not in record.msg

    def test_redacts_authorization_header(self):
        f = SecretRedactionFilter()
        record = self._make_record("authorization=BearereyJhbGciOiJ")
        f.filter(record)
        assert "BearereyJhbGciOiJ" not in record.msg
        assert "[REDACTED]" in record.msg

    def test_redacts_in_args(self):
        f = SecretRedactionFilter()
        record = self._make_record("Value: %s", ("api_key=leaked123",))
        f.filter(record)
        assert "leaked123" not in str(record.args)

    def test_safe_message_unchanged(self):
        f = SecretRedactionFilter()
        record = self._make_record("Fetched 42 jobs from greenhouse")
        f.filter(record)
        assert record.msg == "Fetched 42 jobs from greenhouse"

    def test_case_insensitive(self):
        f = SecretRedactionFilter()
        record = self._make_record("API_KEY=mysecret")
        f.filter(record)
        assert "mysecret" not in record.msg

    def test_returns_true(self):
        f = SecretRedactionFilter()
        record = self._make_record("test")
        assert f.filter(record) is True


# ---------------------------------------------------------------------------
# JsonFormatter
# ---------------------------------------------------------------------------

class TestJsonFormatter:
    def test_produces_valid_json(self):
        fmt = JsonFormatter()
        record = logging.LogRecord(
            name="test.module", level=logging.INFO, pathname="test.py",
            lineno=10, msg="Hello world", args=(), exc_info=None,
        )
        output = fmt.format(record)
        data = json.loads(output)
        assert data["level"] == "INFO"
        assert data["message"] == "Hello world"
        assert "timestamp" in data

    def test_includes_exception(self):
        fmt = JsonFormatter()
        try:
            raise ValueError("boom")
        except ValueError:
            import sys
            record = logging.LogRecord(
                name="test", level=logging.ERROR, pathname="test.py",
                lineno=10, msg="Error occurred", args=(), exc_info=sys.exc_info(),
            )
        output = fmt.format(record)
        data = json.loads(output)
        assert "exception" in data
        assert "boom" in data["exception"]

    def test_unicode_in_message(self):
        fmt = JsonFormatter()
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="test.py",
            lineno=10, msg="Company: ٹیسٹ", args=(), exc_info=None,
        )
        output = fmt.format(record)
        data = json.loads(output)
        assert "ٹیسٹ" in data["message"]


# ---------------------------------------------------------------------------
# setup_logging
# ---------------------------------------------------------------------------

class TestSetupLogging:
    def test_creates_logs_dir(self, tmp_path: Path):
        logs_dir = tmp_path / "logs"
        root = logging.getLogger()
        old_handlers = root.handlers[:]
        root.handlers.clear()
        try:
            setup_logging(logs_dir)
            assert logs_dir.exists()
        finally:
            root.handlers = old_handlers

    def test_creates_log_file(self, tmp_path: Path):
        logs_dir = tmp_path / "logs"
        root = logging.getLogger()
        old_handlers = root.handlers[:]
        root.handlers.clear()
        try:
            setup_logging(logs_dir)
            assert (logs_dir / "jobsearch.log").exists()
        finally:
            root.handlers = old_handlers

    def test_idempotent(self, tmp_path: Path):
        logs_dir = tmp_path / "logs"
        root = logging.getLogger()
        old_handlers = root.handlers[:]
        root.handlers.clear()
        try:
            setup_logging(logs_dir)
            count = len(root.handlers)
            setup_logging(logs_dir)
            assert len(root.handlers) == count
        finally:
            root.handlers = old_handlers


class TestRedactionRegressions:
    """QA L1: the token after an auth scheme word must be redacted too."""

    @pytest.mark.parametrize("msg,secret", [
        ("Authorization: Bearer eyJhbGciOiJIUzI1", "eyJhbGciOiJIUzI1"),
        ("authorization=Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
        ("Header token: token abc123def", "abc123def"),
    ])
    def test_scheme_and_token_redacted(self, msg, secret):
        f = SecretRedactionFilter()
        record = logging.LogRecord("t", logging.INFO, "", 0, msg, (), None)
        f.filter(record)
        assert secret not in record.msg

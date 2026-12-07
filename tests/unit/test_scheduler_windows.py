"""Windows Task Scheduler wrapper: generated XML and the commands it runs (schtasks mocked)."""

from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from jobsearch import scheduler_windows as sw
from jobsearch.config import load_config


@pytest.fixture
def cfg(tmp_project):
    return load_config(tmp_project)


class FakeRunner:
    def __init__(self, rc=0, out="SUCCESS"):
        self.calls: list[list[str]] = []
        self.rc, self.out = rc, out
        self.xml = ""

    def __call__(self, args):
        self.calls.append(args)
        if "/XML" in args:
            self.xml = Path(args[args.index("/XML") + 1]).read_text(encoding="utf-16")
        return subprocess.CompletedProcess(args, self.rc, self.out, "")


def test_xml_schedule_fields(cfg, tmp_path):
    xml = sw.build_task_xml(cfg, r"C:\Py\pythonw.exe", tmp_path,
                            now=datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc))
    assert "<StartBoundary>2026-12-07T00:00:00+05:00</StartBoundary>" in xml   # 00:00 Asia/Karachi
    assert "<Interval>PT2H</Interval>" in xml and "<Duration>P1D</Duration>" in xml
    for needle in ("<StartWhenAvailable>true", "<MultipleInstancesPolicy>IgnoreNew",
                   "<DisallowStartIfOnBatteries>false", "<ExecutionTimeLimit>PT30M",
                   "<LogonType>InteractiveToken", "<RunLevel>LeastPrivilege"):
        assert needle in xml
    assert "<Arguments>-m jobsearch refresh --trigger scheduled</Arguments>" in xml
    assert f"<WorkingDirectory>{tmp_path}</WorkingDirectory>" in xml


def test_xml_escapes_paths(cfg):
    xml = sw.build_task_xml(cfg, r"C:\A&B\python.exe", Path(r"C:\x<y"))
    assert r"C:\A&amp;B\python.exe" in xml and r"C:\x&lt;y" in xml


def test_interval_from_config(cfg, tmp_path):
    cfg.settings.refresh["interval_hours"] = 3
    assert "<Interval>PT3H</Interval>" in sw.build_task_xml(cfg, "py", tmp_path)


def test_install_status_remove_only_run_schtasks(cfg, tmp_path):
    runner = FakeRunner()
    ok, _ = sw.install(cfg, tmp_path, runner=runner, python_exe="py.exe")
    assert ok and "refresh --trigger scheduled" in runner.xml
    sw.remove(runner=runner)
    runner.out = "Status: Ready\nNext Run Time: 12/7/2026 4:00:00 PM\nLast Result: 0\n"
    info = sw.status(runner=runner)
    assert info["installed"] == "yes" and info["Status"] == "Ready" and info["Last Result"] == "0"
    assert all(call[0] == "schtasks" for call in runner.calls)
    assert [c[1] for c in runner.calls] == ["/Create", "/Delete", "/Query"]
    assert all(sw.TASK_NAME in c for c in runner.calls)


def test_install_failure_reported(cfg, tmp_path):
    ok, msg = sw.install(cfg, tmp_path, runner=FakeRunner(rc=1, out="ERROR: Access is denied."),
                         python_exe="py")
    assert not ok and "denied" in msg


def test_status_when_not_installed():
    assert sw.status(runner=FakeRunner(rc=1, out="")) == {"installed": "no"}

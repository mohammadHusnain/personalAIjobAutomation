"""Windows Task Scheduler integration for the automatic refresh.

`python -m jobsearch schedule install` registers one per-user task that runs
`<python> -m jobsearch refresh --trigger scheduled` every refresh.interval_hours, aligned to
00:00 in refresh.timezone. It runs while you are logged in, even with the web app closed.
Missed runs (PC asleep) start as soon as possible afterwards; a still-running instance blocks
a second one; the SQLite lease in refresh.py also stops overlap with a manual refresh.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Callable
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from .config import Config

TASK_NAME = "JobSearch Refresh"
Runner = Callable[[list[str]], subprocess.CompletedProcess]


def _default_runner(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=60)


def scheduler_python(executable: str | None = None) -> str:
    """pythonw.exe (no console window every 2 hours) next to the current python, if present."""
    exe = Path(executable or sys.executable)
    windowless = exe.with_name("pythonw.exe")
    return str(windowless if windowless.exists() else exe)


def build_task_xml(config: Config, python_exe: str, project_dir: Path, now: datetime | None = None) -> str:
    """Task Scheduler XML (schema 1.2). The start boundary carries the configured timezone's
    UTC offset, so the slots stay at 00:00/02:00/... there whatever the PC's timezone is."""
    from .refresh import interval_hours
    tz = ZoneInfo(config.settings.timezone)
    local_now = (now or datetime.now(timezone.utc)).astimezone(tz)
    start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    hours = interval_hours(config)
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Job Search: fetch new jobs every {hours} hours ({escape(config.settings.timezone)}). Read-only; never applies or sends anything.</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{start.isoformat()}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
      <Repetition>
        <Interval>PT{hours}H</Interval>
        <Duration>P1D</Duration>
        <StopAtDurationEnd>false</StopAtDurationEnd>
      </Repetition>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT30M</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(python_exe)}</Command>
      <Arguments>-m jobsearch refresh --trigger scheduled</Arguments>
      <WorkingDirectory>{escape(str(project_dir))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def install(config: Config, project_dir: Path, runner: Runner = _default_runner,
            python_exe: str | None = None) -> tuple[bool, str]:
    """Create or replace the task. Returns (ok, message)."""
    xml = build_task_xml(config, python_exe or scheduler_python(), project_dir)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "jobsearch_refresh_task.xml"
        path.write_text(xml, encoding="utf-16")
        proc = runner(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", str(path), "/F"])
    out = (proc.stdout or proc.stderr or "").strip()
    return proc.returncode == 0, out


def remove(runner: Runner = _default_runner) -> tuple[bool, str]:
    proc = runner(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])
    return proc.returncode == 0, (proc.stdout or proc.stderr or "").strip()


def status(runner: Runner = _default_runner) -> dict[str, str]:
    """Selected fields of `schtasks /Query /V /FO LIST`, or {'installed': 'no'}."""
    proc = runner(["schtasks", "/Query", "/TN", TASK_NAME, "/V", "/FO", "LIST"])
    if proc.returncode != 0:
        return {"installed": "no"}
    wanted = {"Status", "Next Run Time", "Last Run Time", "Last Result", "Task To Run", "Start In"}
    info = {"installed": "yes"}
    for line in (proc.stdout or "").splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() in wanted and key.strip() not in info:
            info[key.strip()] = value.strip()
    return info

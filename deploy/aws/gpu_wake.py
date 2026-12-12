#!/usr/bin/env python3
"""On-demand wake-up of the GPU server. Runs on the MAIN server every 3 minutes (callsight-gpu-wake.timer).

Each run:
  1. Outside 08:00-23:45 Riyadh time: do nothing.
  2. Ask the database how many calls wait for the GPU and for how long (python -m callsight gpu-work --oldest).
  3. Start the GPU server when the oldest call has waited WAIT_MIN minutes. From 23:30 any waiting call is enough,
     so calls of the late evening are not left for the morning.
  4. AWS refuses (no free GPU server, or ours is still powering off): nothing is lost, the next run asks again.

Why not start for every single call: each start costs about 3 minutes of empty running, so on a busy day that would
cost more than the old "every 30 minutes" schedule. MIN_GAP_MIN (time between two starts) limits the number of starts
when something is broken and the GPU server keeps powering off without finishing. The start time is therefore written
BEFORE AWS is asked and taken back only when AWS says no: if it cannot be written, nothing is started.

The GPU server still decides by itself when to power off (gpu_run.py). This script can only start it: the AWS
permission of the main server allows ec2:StartInstances on that one server and nothing else. No AWS key is stored.

  gpu_wake.py            one normal run
  gpu_wake.py --check    only test the AWS permission, start nothing

Settings (/etc/callsight/gpu-wake.conf): GPU_INSTANCE_ID, AWS_REGION. Needs the Ubuntu package python3-boto3.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from datetime import datetime, time as clock_time, timedelta, timezone
from pathlib import Path
from typing import Callable

WAIT_MIN = 20                       # start when the oldest call has waited this long
MIN_GAP_MIN = 20                    # at least this long between two starts
LATE_GAP_MIN = 10                   # the same from LAST_PASS on, so a start at 23:27 does not block the last pass
DAY_START = clock_time(8, 0)        # Riyadh time
LAST_PASS = clock_time(23, 30)      # from here on any waiting call is enough
DAY_END = clock_time(23, 45)
RIYADH = timezone(timedelta(hours=3))
TRY_AGAIN = {"InsufficientInstanceCapacity": "AWS has no free GPU server right now",
             "VcpuLimitExceeded": "the GPU server is probably still powering off",
             "IncorrectInstanceState": "the GPU server is still powering off",
             "RequestLimitExceeded": "AWS is busy"}
REPO = Path(os.environ.get("CALLSIGHT_DIR", "/opt/callsight"))
STATE = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/callsight-gpu-wake")) / "last-start"


def why_start(count: int, oldest_min: int, now: datetime, last_start: float | None) -> str | None:
    """The reason to start the GPU server now, or None."""
    local = now.astimezone(RIYADH).time()
    if count <= 0 or not DAY_START <= local < DAY_END:
        return None
    gap = LATE_GAP_MIN if local >= LAST_PASS else MIN_GAP_MIN
    if last_start is not None and 0 <= now.timestamp() - last_start < gap * 60:
        return None
    if oldest_min >= WAIT_MIN:
        return f"{count} waiting, oldest {oldest_min} min"
    return f"{count} waiting, last pass of the day" if local >= LAST_PASS else None


def run(work: Callable[[], tuple[int, int] | None], start: Callable[[], str], *, now: datetime,
        last_start: float | None, save: Callable[[float | None], object], log: Callable[[str], object] = print) -> int:
    """One run. `start` returns the state the server was in before; it raises an exception with the AWS error code in
    .response (botocore ClientError) when AWS refuses. Returns the exit code: 1 = somebody must look at it."""
    if not DAY_START <= now.astimezone(RIYADH).time() < DAY_END:
        return 0
    answer = work()
    if answer is None:
        log("work left unknown (is the worker running?): nothing started")
        return 1
    reason = why_start(*answer, now, last_start)
    if reason is None:
        return 0
    try:
        save(now.timestamp())
    except OSError as exc:
        log(f"not started ({reason}): the start time cannot be written ({type(exc).__name__})")
        return 1
    try:
        before = start()
    except Exception as exc:                      # noqa: BLE001
        code = error_code(exc)
        if getattr(exc, "response", None):        # AWS said no. Without an answer it may have started: the note stays
            save(last_start)
        if code in TRY_AGAIN:
            log(f"not started ({reason}): {TRY_AGAIN[code]} [{code}]; next try in 3 minutes")
            return 0
        log(f"not started ({reason}): {code}")
        return 1
    if before == "running":                       # already on = it is working on them: this was no start
        save(last_start)
    else:
        log(f"GPU server started: {reason}")
    return 0


def error_code(exc: Exception) -> str:
    """"Server.InsufficientInstanceCapacity" -> "InsufficientInstanceCapacity"; no AWS code -> the exception's name."""
    code = (getattr(exc, "response", None) or {}).get("Error", {}).get("Code")
    return code.split(".")[-1] if code else type(exc).__name__


# ---------- the real commands ----------

def _work() -> tuple[int, int] | None:
    """Last line of stdout = "<calls> <minutes>"; anything else (exit code, timeout, text) = unknown."""
    cmd = ["docker", "compose", "-f", "docker-compose.yml", "-f", "deploy/aws/compose.main.yml",
           "exec", "-T", "worker", "python", "-m", "callsight", "gpu-work", "--oldest"]
    try:
        r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=90)
    except (subprocess.TimeoutExpired, OSError):
        return None
    lines = r.stdout.strip().splitlines()
    m = re.fullmatch(r"(\d+) (\d+)", lines[-1].strip()) if r.returncode == 0 and lines else None
    return (int(m[1]), int(m[2])) if m else None


def _ec2():
    import boto3                                  # python3-boto3; signs with the main server's own AWS role
    from botocore.config import Config
    return boto3.client("ec2", region_name=os.environ["AWS_REGION"],
                        config=Config(connect_timeout=5, read_timeout=20, retries={"total_max_attempts": 2}))


def _start() -> str:
    r = _ec2().start_instances(InstanceIds=[os.environ["GPU_INSTANCE_ID"]])
    return r["StartingInstances"][0]["PreviousState"]["Name"]


def _last_start() -> float | None:
    try:
        return float(STATE.read_text())
    except (OSError, ValueError):
        return None


def _save(t: float | None) -> None:
    if t is None:
        STATE.unlink(missing_ok=True)
    else:
        STATE.write_text(str(t))


def check() -> int:
    """AWS answers a permitted "dry run" with the error code DryRunOperation."""
    try:
        _ec2().start_instances(InstanceIds=[os.environ["GPU_INSTANCE_ID"]], DryRun=True)
    except Exception as exc:                      # noqa: BLE001
        code = error_code(exc)
        if code == "DryRunOperation":
            print("AWS permission OK: this server may start the GPU server")
            return 0
        print(f"AWS permission NOT OK: {code}", file=sys.stderr)
        return 1
    print("unexpected answer to the dry run", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    if argv == ["--check"]:
        return check()
    if argv:
        print("usage: gpu_wake.py [--check]", file=sys.stderr)
        return 2
    return run(_work, _start, now=datetime.fromtimestamp(time.time(), timezone.utc), last_start=_last_start(),
               save=_save, log=lambda m: print(m, flush=True))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

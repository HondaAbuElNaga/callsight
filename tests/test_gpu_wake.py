"""On-demand wake-up of the AWS GPU server (deploy/aws/gpu_wake.py): when it starts the server, what it does when AWS
refuses. No AWS, no Docker: both are fakes."""
import importlib.util
from datetime import datetime, timedelta, timezone

import pytest

from callsight.config import ROOT

_spec = importlib.util.spec_from_file_location("gpu_wake", ROOT / "deploy" / "aws" / "gpu_wake.py")
gpu_wake = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gpu_wake)


def at(hour, minute=0):
    """A Riyadh wall-clock time, as UTC."""
    return datetime(2026, 12, 13, hour, minute, tzinfo=timezone.utc) - timedelta(hours=3)


class AwsError(Exception):
    def __init__(self, code):
        super().__init__("message with account details")
        self.response = {"Error": {"Code": code}}


class Box:
    def __init__(self, work=(1, 30), before="stopped"):
        self.work, self.before, self.starts, self.saved, self.lines = work, before, 0, [], []

    def start(self):
        self.starts += 1
        if isinstance(self.before, Exception):
            raise self.before
        return self.before

    def run(self, now=None, last_start=None):
        return gpu_wake.run(lambda: self.work, self.start, now=now or at(12), last_start=last_start,
                            save=self.saved.append, log=self.lines.append)


@pytest.mark.parametrize("count,oldest,now,starts", [
    (0, 0, at(12), False),                  # nothing waits
    (5, 4, at(12), False),                  # not long enough yet: collect a few calls
    (1, 5, at(12), True),
    (9, 500, at(7, 59), False),             # night: the calls wait for 08:00
    (9, 500, at(8), True),
    (1, 2, at(23, 29), False),
    (1, 2, at(23, 30), True),               # last pass: do not leave it for the morning
    (0, 0, at(23, 30), False),
    (1, 60, at(23, 44), True),
    (1, 60, at(23, 45), False),
])
def test_when_it_starts(count, oldest, now, starts):
    assert (gpu_wake.why_start(count, oldest, now, None) is not None) is starts


def test_at_least_10_minutes_between_two_starts():
    now = at(12)
    def ago(minutes):
        return now.timestamp() - minutes * 60
    assert gpu_wake.why_start(3, 90, now, ago(9)) is None
    assert gpu_wake.why_start(3, 90, now, ago(10)) is not None
    assert gpu_wake.why_start(3, 90, now, ago(-5)) is not None      # a time in the future (clock corrected) is ignored


def test_a_late_start_does_not_block_the_last_pass():
    started = at(23, 27).timestamp()
    assert gpu_wake.why_start(1, 1, at(23, 36), started) is None
    assert gpu_wake.why_start(1, 1, at(23, 39), started) is not None    # not left for the morning


def test_start_without_an_answer_stays_noted():
    """A timeout can hide a start that worked: the gap must count from it."""
    box = Box(before=TimeoutError())
    assert box.run(last_start=5.0) == 1 and box.saved == [at(12).timestamp()]


def test_nothing_is_started_when_the_time_cannot_be_written():
    box = Box()
    def full(_):
        raise OSError("disk full")
    assert gpu_wake.run(lambda: (1, 30), box.start, now=at(12), last_start=None, save=full, log=box.lines.append) == 1
    assert box.starts == 0


def test_real_note_file(tmp_path, monkeypatch):
    monkeypatch.setattr(gpu_wake, "STATE", tmp_path / "last-start")
    assert gpu_wake._last_start() is None
    gpu_wake._save(12.5)
    assert gpu_wake._last_start() == 12.5
    gpu_wake._save(None)
    gpu_wake._save(None)
    assert gpu_wake._last_start() is None


def test_started_and_noted():
    box = Box()
    assert box.run() == 0
    assert box.starts == 1 and box.saved == [at(12).timestamp()] and "started" in box.lines[0]


def test_already_running_is_silent_and_not_counted_as_a_start():
    box = Box(before="running")
    assert box.run(last_start=5.0) == 0
    assert box.starts == 1 and box.saved[-1] == 5.0 and box.lines == []


@pytest.mark.parametrize("code", ["InsufficientInstanceCapacity", "Server.InsufficientInstanceCapacity",
                                  "VcpuLimitExceeded", "Client.VcpuLimitExceeded", "IncorrectInstanceState"])
def test_refused_by_aws_is_tried_again_next_run(code):
    box = Box(before=AwsError(code))
    assert box.run() == 0
    assert box.saved[-1] is None and "next try" in box.lines[0]     # the note is taken back: the gap does not apply


def test_missing_permission_is_an_error_without_details():
    box = Box(before=AwsError("UnauthorizedOperation"))
    assert box.run() == 1
    assert "UnauthorizedOperation" in box.lines[0] and "account" not in box.lines[0]
    assert Box(before=OSError("x")).run() == 1


def test_unknown_work_starts_nothing():
    box = Box(work=None)
    assert box.run() == 1 and box.starts == 0


def test_at_night_the_database_is_not_even_asked():
    def asked():
        raise AssertionError("asked")
    assert gpu_wake.run(asked, asked, now=at(3), last_start=None, save=asked, log=asked) == 0


def test_work_command_output_parsing(monkeypatch):
    class R:
        def __init__(self, code, out):
            self.returncode, self.stdout = code, out

    def fake(result):
        monkeypatch.setattr(gpu_wake.subprocess, "run", lambda *a, **k: result)
        return gpu_wake._work()
    assert fake(R(0, "warning\n7 42\n")) == (7, 42) and fake(R(0, "0 0\n")) == (0, 0)
    assert fake(R(1, "7 42\n")) is None and fake(R(0, "")) is None and fake(R(0, "7\n")) is None


def test_check_reads_the_dry_run_answer(monkeypatch, capsys):
    class Ec2:
        def __init__(self, code):
            self.code = code

        def start_instances(self, InstanceIds, DryRun):
            assert InstanceIds == ["i-0abc"] and DryRun is True
            raise AwsError(self.code)
    monkeypatch.setenv("GPU_INSTANCE_ID", "i-0abc")
    monkeypatch.setattr(gpu_wake, "_ec2", lambda: Ec2("DryRunOperation"))
    assert gpu_wake.main(["--check"]) == 0
    monkeypatch.setattr(gpu_wake, "_ec2", lambda: Ec2("UnauthorizedOperation"))
    assert gpu_wake.main(["--check"]) == 1

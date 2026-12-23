"""Employee shifts + holidays (spec 2026-11-30-shifts, config/shifts.yaml). One place for "which work day is this
call", "when is its form due" and "does a missed call count". Extensions without a shift, and calls before the
file's `from` day, keep the old rule: the work day ends 21:30 (a call after 21:30 is the next day's), form due 21:30
that work day, every missed call counts, no holidays."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

import yaml

from .config import RIYADH, ROOT

OLD_DAY_END = time(21, 30)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass(frozen=True)
class Shift:
    start: time
    day_end: time
    missed_until: time
    form_due: time
    days_off: frozenset[int] = frozenset()   # his own weekly days off, on top of the team holidays (2026-12-12)


@dataclass(frozen=True)
class Rules:
    since: date | None                  # new rules apply to calls from this Riyadh day
    holidays: frozenset[int]            # date.weekday() numbers
    shifts: dict[str, Shift]
    joined: dict[str, date] = field(default_factory=dict)   # ext -> first Riyadh day his calls count (spec 2026-12-01)


def _t(v) -> time:
    if isinstance(v, int):                  # YAML reads an unquoted 13:00 as 780 (minutes)
        return time(*divmod(v, 60))
    h, m = str(v).split(":")
    return time(int(h), int(m))


def _weekdays(names) -> frozenset[int]:
    days = [str(d).strip().lower() for d in names or []]
    if bad := [d for d in days if d not in WEEKDAYS]:
        raise ValueError(f"shifts.yaml: unknown holiday {bad} (use monday .. sunday)")
    return frozenset(WEEKDAYS.index(d) for d in days)


def parse_shift(ext, v: dict) -> Shift:
    sh = Shift(_t(v["start"]), _t(v["day_end"]), _t(v["missed_until"]), _t(v["form_due"]),
               _weekdays(v.get("days_off")))
    if not (sh.start < sh.day_end <= sh.missed_until and sh.start < sh.form_due):
        raise ValueError(f"work hours of extension {ext}: times out of order")
    return sh


def parse(data: dict) -> Rules:
    since = data.get("from")
    if isinstance(since, str):
        since = date.fromisoformat(since)
    hol = _weekdays(data.get("holidays"))
    shifts = {}
    for ext, v in (data.get("shifts") or {}).items():
        shifts[str(ext)] = parse_shift(ext, v)
    joined = {}
    for ext, d in (data.get("joined") or {}).items():
        joined[str(ext)] = d if isinstance(d, date) else date.fromisoformat(str(d))
    return Rules(since, hol, shifts, joined)


def _file() -> Path:
    return Path(os.getenv("SHIFTS_FILE", str(ROOT / "config" / "shifts.yaml")))


@lru_cache(maxsize=1)
def file_rules() -> Rules:
    p = _file()
    if not p.exists():
        return Rules(None, frozenset(), {})
    return parse(yaml.safe_load(p.read_text(encoding="utf-8")) or {})


def rules() -> Rules:
    """The file + the extensions added on the admin page (spec 2026-12-23-team-editor)."""
    from . import roster
    return roster.merged_rules(file_rules())


def joined_at(ext: str | None) -> datetime | None:
    """Spec 2026-12-01-supervisor-agent: an extension that joined the team later (114 = the supervisor who also
    answers calls) counts only from 00:00 Riyadh of its `joined` day: older calls need no form, a missed call
    before it is not missed, and its KPI % starts there. None = always counted."""
    d = rules().joined.get(ext or "")
    return datetime.combine(d, time(0), RIYADH) if d else None


def joined_map() -> dict[str, datetime]:
    return {e: datetime.combine(d, time(0), RIYADH) for e, d in rules().joined.items()}


def _since_dt(r: Rules) -> datetime | None:
    return datetime.combine(r.since, time(0), RIYADH) if r.since else None


def shift_for(ext: str | None, t: datetime) -> Shift | None:
    """The employee's shift when the new rules apply to a moment `t`, else None (old rule)."""
    r = rules()
    since = _since_dt(r)
    if ext is None or since is None or t < since:
        return None
    return r.shifts.get(ext)


def is_work_date(d: date, sh: Shift | None = None) -> bool:
    """Not a team holiday and, for an employee's shift, not one of his own days off."""
    return d.weekday() not in rules().holidays and not (sh and d.weekday() in sh.days_off)


def _next_work_date(d: date, sh: Shift) -> date:
    for _ in range(7):
        if is_work_date(d, sh):
            return d
        d += timedelta(days=1)
    return d


def work_date(ext: str | None, t: datetime) -> date:
    """The work day a moment belongs to: after the day's end -> the next day; a holiday -> the next work day."""
    local = t.astimezone(RIYADH)
    sh = shift_for(ext, t)
    end = sh.day_end if sh else OLD_DAY_END
    d = local.date() + timedelta(days=1) if local.time() >= end else local.date()
    return _next_work_date(d, sh) if sh else d


def page_date(ext: str | None, t: datetime) -> date:
    """The day a call's form shows on the follow-up page: its work day (new rules), the calendar day before."""
    return work_date(ext, t) if shift_for(ext, t) else t.astimezone(RIYADH).date()


def form_due(ext: str | None, t: datetime) -> datetime:
    """Form / note / reply after moment `t` is due at the end of its work day (form_due; 21:30 old rule)."""
    sh = shift_for(ext, t)
    return datetime.combine(work_date(ext, t), sh.form_due if sh else OLD_DAY_END, RIYADH)


def work_day_end(ext: str | None, t: datetime) -> datetime:
    """End of the work day `t` belongs to (day_end; 21:30 old rule): a recall must come before this."""
    sh = shift_for(ext, t)
    return datetime.combine(work_date(ext, t), sh.day_end if sh else OLD_DAY_END, RIYADH)


def day_start(ext: str | None, d: date) -> datetime:
    """Start of work day `d` for this employee = the end of his previous work day (a holiday has no work, so
    work day Saturday starts Thursday at day_end). Old rule: (d-1) 21:30."""
    old = datetime.combine(d - timedelta(days=1), OLD_DAY_END, RIYADH)
    r = rules()
    sh = r.shifts.get(ext or "")
    if sh is None or r.since is None or d <= r.since:
        return old
    p = d - timedelta(days=1)
    for _ in range(7):
        if is_work_date(p, sh):
            break
        p -= timedelta(days=1)
    return datetime.combine(p, sh.day_end, RIYADH)


def missed_counts(ext: str | None, t: datetime) -> bool:
    """Does a call that rang him at `t` and nobody answered count as missed? Only inside his shift
    (start .. missed_until) on a work day. Old rule: always. Never before the day he joined the team."""
    j = joined_at(ext)
    if j is not None and t < j:
        return False
    sh = shift_for(ext, t)
    if sh is None:
        return True
    local = t.astimezone(RIYADH)
    return is_work_date(local.date(), sh) and sh.start <= local.time() < sh.missed_until

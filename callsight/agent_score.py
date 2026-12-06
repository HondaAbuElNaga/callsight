"""Customer-service employee KPI % (spec 2026-11-23-agent-kpi). Page only (not the PDF); kept in the KPI
snapshots of closed periods (kpi.save_snapshots).

Three parts, each 0-100 in steps of 10, and the final KPI = the average of the parts that have data:
1. Answering: (answered + recalled) / (answered + missed), rounded UP to the next 10. Missed = an inbound call that rang
   his extension and nobody answered (once per call); recalled = a real-try outbound call (followups.proper_try_sql)
   by any customer-service extension to the same number (last 9 digits) after the call, before the end of that call's
   work day (21:30). A missed call without a number cannot be recalled and is left out.
   The queue rings every agent at once and the PBX records only the one who answered (2026-12-06), so a queue call
   the customer left after waiting >= 10 s (abandoned_queue) is missed for every agent whose shift covers it and who
   was not on another call during the wait. Only for an agent with a shift (shifts.yaml), from its `from` day; once
   per number per his work day; not when the customer got through (an answered inbound) later that work day.
2. Forms: forms filled on time / forms due (followups rules), rounded UP to the next 10.
   Show-only (not in the KPI): of his tickets (filled forms, not "no follow-up"), how many he closed himself with a
   solution (solved_first + solved_after) and how many reached a forward person (forward sent). One ticket is in
   one circle at most: solved by him wins over forwarded.
3. AHT (talk + hold of answered inbound): <= 7 min -> 100, then -10 for every started 3 minutes, never below 0.
The period's days are work days: day D = (D-1) 21:30 .. D 21:30 Riyadh (a call after 21:30 is the next day's work).
Spec 2026-11-30-shifts (config/shifts.yaml): an employee with a shift has his own work day (ends at his day_end,
holidays skipped), and a missed call counts only inside his shift (start .. missed_until) on a work day.
"""
from __future__ import annotations

from bisect import bisect_left
from datetime import date, datetime

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import followups, shifts
from .db.models import Call, CallLeg, norm_number

TEAM = "customer_service"
AHT_FULL_SECONDS = 7 * 60
AHT_STEP_SECONDS = 3 * 60
QUEUE_MIN_WAIT = 10          # a shorter wait in the queue: nobody could answer, missed for no one


def band_up(part: int, whole: int) -> int | None:
    """part/whole rounded UP to the next 10 (95% -> 100, 90% -> 90, 85% -> 90); None when nothing to count."""
    if whole <= 0:
        return None
    return -(-10 * part // whole) * 10


def aht_score(aht: float | None) -> int | None:
    if aht is None:
        return None
    if aht <= AHT_FULL_SECONDS:
        return 100
    steps = -(-(aht - AHT_FULL_SECONDS) // AHT_STEP_SECONDS)
    return max(0, 100 - 10 * int(steps))


def final(*parts: int | None) -> float | None:
    got = [p for p in parts if p is not None]
    return sum(got) / len(got) if got else None


def window(start: date, end: date, ext: str | None = None) -> tuple[datetime, datetime]:
    """[start, end) days as work days: (start-1) 21:30 .. (end-1) 21:30 Riyadh; an employee with a shift: from the
    end of his work day before `start` to the end of his work day before `end`; never before the day he joined."""
    lo, hi = shifts.day_start(ext, start), shifts.day_start(ext, end)
    j = shifts.joined_at(ext)            # joined the team later (spec 2026-12-01): counts only from that day
    if j is not None and lo < j:
        lo = min(j, hi)
    return lo, hi


def _answering(s: Session, lo, hi, exts: list[str], callers: list[str]) -> dict[str, dict]:
    out = {e: {"answered": 0, "missed": 0, "recalled": 0} for e in exts}
    for e, n in s.execute(select(Call.agent_ext, func.count()).where(
            Call.direction == "inbound", Call.status == "answered", Call.agent_ext.in_(exts),
            Call.start_time >= lo, Call.start_time < hi).group_by(Call.agent_ext)):
        out[e]["answered"] = n
    missed = s.execute(select(CallLeg.to_number, Call.id, Call.start_time, Call.end_time, Call.customer_number)
                       .join(Call, Call.id == CallLeg.call_id)
                       .where(CallLeg.kind == "extension", CallLeg.to_number.in_(exts),
                              func.coalesce(func.upper(CallLeg.disposition), "") != "ANSWERED",
                              Call.direction == "inbound", Call.status != "answered",
                              norm_number(Call.customer_number) != "",
                              Call.start_time >= lo, Call.start_time < hi)
                       .distinct()).all()
    missed = [tuple(m) for m in missed if shifts.missed_counts(m[0], m[2])]   # outside his shift / holiday: not missed
    missed += _queue_missed(s, lo, hi, exts, {(m[0], m[1]) for m in missed})
    recalled = _recalled(s, {(ext, cid, start, end, num) for ext, cid, start, end, num in missed}, callers, lo, hi)
    for ext, cid, *_ in missed:
        out[ext]["missed"] += 1
        out[ext]["recalled"] += (ext, cid) in recalled
    return out


def _queue_missed(s: Session, lo, hi, exts: list[str], seen: set) -> list[tuple]:
    """(ext, call id, start, end, number) of the team's queue calls left after >= QUEUE_MIN_WAIT s, for every
    agent with a shift (shifts.yaml, from its `from` day: before that nobody had set hours) inside it, and free
    during the customer's wait in the queue (busy = his own answered extension leg, from pick-up, or his outbound
    call). Once per number per his work day; none when the customer got through later that work day."""
    calls = s.execute(select(Call.id, Call.start_time, Call.end_time, Call.customer_number, Call.wait_seconds).where(
        Call.direction == "inbound", Call.status == "abandoned_queue", Call.team == TEAM,
        Call.wait_seconds >= QUEUE_MIN_WAIT, norm_number(Call.customer_number) != "",
        Call.start_time >= lo, Call.start_time < hi).order_by(Call.start_time)).all()
    if not calls:
        return []
    b_lo, b_hi = lo - timedelta(days=1), hi + timedelta(days=1)
    busy: dict[str, list[tuple[datetime, datetime]]] = {}
    for e, st, ring, dur, talk in s.execute(select(
            CallLeg.to_number, CallLeg.start_time, CallLeg.ring_duration, CallLeg.duration, CallLeg.talk_duration)
            .join(Call, Call.id == CallLeg.call_id)
            .where(CallLeg.kind == "extension", CallLeg.to_number.in_(exts),
                   func.upper(CallLeg.disposition) == "ANSWERED", Call.direction == "inbound",
                   CallLeg.start_time >= b_lo, CallLeg.start_time < b_hi)):
        up = st + timedelta(seconds=ring or 0)                         # picked up (a transfer: his own leg)
        busy.setdefault(e, []).append((up, max(up + timedelta(seconds=talk or 0), st + timedelta(seconds=dur or 0))))
    for e, st, en in s.execute(select(Call.agent_ext, Call.start_time, Call.end_time).where(
            Call.agent_ext.in_(exts), Call.direction == "outbound",
            Call.start_time >= b_lo, Call.start_time < b_hi)):
        busy.setdefault(e, []).append((st, en))
    merged = {e: _merge(v) for e, v in busy.items()}
    got_through: dict[str, list[datetime]] = {}                       # later answered inbound from the same number
    for num, t in s.execute(select(Call.customer_number, Call.start_time).where(
            Call.direction == "inbound", Call.status == "answered", Call.team == TEAM,
            Call.start_time >= lo, Call.start_time < b_hi)):
        got_through.setdefault(_digits9(num), []).append(t)
    out, once = [], set()
    for cid, st, en, num, wait in calls:
        end = en or st
        w_st = max(st, end - timedelta(seconds=wait))                 # the wait in the queue (the IVR before it is not)
        d9 = _digits9(num)
        for e in exts:
            if (e, cid) in seen or shifts.shift_for(e, st) is None or not shifts.missed_counts(e, st):
                continue
            key = (e, d9, shifts.work_date(e, st))
            if key in once or _overlaps(merged.get(e, []), w_st, end):
                continue
            until = followups.work_day_end(st, e)
            if any(end < t < until for t in got_through.get(d9, ())):
                continue
            once.add(key)
            out.append((e, cid, st, en, num))
    return out


def _merge(spans: list[tuple[datetime, datetime]]) -> tuple[list[datetime], list[datetime]]:
    """Busy spans sorted and joined: (starts, ends) of disjoint spans, for a bisect lookup."""
    starts: list[datetime] = []
    ends: list[datetime] = []
    for a, b in sorted(spans):
        if ends and a <= ends[-1]:
            ends[-1] = max(ends[-1], b)
        else:
            starts.append(a)
            ends.append(b)
    return starts, ends


def _overlaps(m, a: datetime, b: datetime) -> bool:
    """Does any merged busy span overlap (a, b)?"""
    if not m:
        return False
    starts, ends = m
    i = bisect_left(starts, b) - 1                                    # the last span starting before b
    return i >= 0 and ends[i] > a


def _digits9(number: str | None) -> str:
    return "".join(ch for ch in (number or "") if ch.isdigit())[-9:]


def _recalled(s: Session, calls: set, callers: list[str], lo: datetime, hi: datetime) -> set[tuple[str, int]]:
    """(ext, call id) of missed calls (one call can be missed by several agents, each with his own work day end) with a real-try team callback after the call and before the end of its work day.
    One query: every real-try team outbound call of the window (+3 days: a call's work day ends <= hi + 3 days,
    a holiday in between)."""
    if not calls:
        return set()
    tries: dict[str, list[datetime]] = {}
    for num, t in s.execute(select(Call.customer_number, Call.start_time).where(
            Call.direction == "outbound", Call.agent_ext.in_(callers), followups.proper_try_sql(Call),
            Call.start_time > lo, Call.start_time < hi + timedelta(days=3))):
        tries.setdefault(_digits9(num), []).append(t)
    got: set[tuple[str, int]] = set()
    for ext, cid, start, end, num in calls:
        after, until = end or start, followups.work_day_end(start, ext)
        if any(after < t < until for t in tries.get(_digits9(num), ())):
            got.add((ext, cid))
    return got


def _forms(s: Session, lo, hi, exts: list[str], callers: list[str], now: datetime) -> dict[str, dict]:
    out = {e: {"due": 0, "on_time": 0, "tickets": 0, "solved": 0, "forwarded": 0} for e in exts}
    st = followups.settings(s)
    start, since = st[followups.SETTING_START], st[followups.SETTING_KPI]
    if start is None:
        return out
    count_from = max(start, since) if since else start
    for r in followups.rows(s, exts, count_from, lo, hi, callers=callers):
        b = out[r.call.agent_ext]
        f = r.form
        if f is not None and not f.no_followup:
            b["tickets"] += 1
            if r.step(now) in ("solved_first", "solved_after"):
                b["solved"] += 1
            elif f.responsible_kind == "forward" and f.forward_status == "sent":
                b["forwarded"] += 1
        state = followups.form_state(r.call, f, now)
        if state == "missing":                 # deadline not passed and not filled yet
            continue
        b["due"] += 1
        b["on_time"] += state == "on_time"
    return out


def _aht(s: Session, lo, hi, exts: list[str]) -> dict[str, float]:
    handle = Call.talk_seconds + func.coalesce(Call.hold_seconds, 0)
    rows = s.execute(select(Call.agent_ext, func.avg(handle)).where(
        Call.direction == "inbound", Call.status == "answered", Call.agent_ext.in_(exts),
        Call.start_time >= lo, Call.start_time < hi).group_by(Call.agent_ext))
    return {e: float(a) for e, a in rows if a is not None}


def compute(s: Session, start: date, end: date, exts: list[str], team_exts: list[str],
            now: datetime | None = None) -> dict:
    """Per customer-service extension in `exts` (others are skipped): the 3 parts and the final KPI."""
    now = now or followups._utcnow()
    exts = [e for e in exts if e in set(team_exts)]
    lo, hi = window(start, end)
    out = {"from": lo.isoformat(), "to": hi.isoformat(), "agents": {}}
    if not exts:
        return out
    by_win: dict[tuple[datetime, datetime], list[str]] = {}     # one set of queries per work-day window
    for e in exts:
        by_win.setdefault(window(start, end, e), []).append(e)
    ans, forms, aht = {}, {}, {}
    for (w_lo, w_hi), es in by_win.items():
        ans.update(_answering(s, w_lo, w_hi, es, team_exts))
        forms.update(_forms(s, w_lo, w_hi, es, team_exts, now))
        aht.update(_aht(s, w_lo, w_hi, es))
    for e in exts:
        a, f = ans[e], forms[e]
        p1 = band_up(a["answered"] + a["recalled"], a["answered"] + a["missed"])
        p2 = band_up(f["on_time"], f["due"])
        p3 = aht_score(aht.get(e))
        out["agents"][e] = {**a, "answer_score": p1, "forms_due": f["due"], "forms_on_time": f["on_time"],
                            "forms_score": p2, "tickets": f["tickets"], "solved": f["solved"],
                            "forwarded": f["forwarded"], "aht": aht.get(e), "aht_score": p3, "kpi": final(p1, p2, p3)}
    return out


def team_exts(ext_team: dict[str, str]) -> list[str]:
    return sorted(e for e, t in ext_team.items() if t == TEAM)


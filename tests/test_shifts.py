"""Employee shifts + Friday holiday (spec 2026-11-30-shifts): config/shifts.yaml rules, form deadlines, the KPI
score's work days / missed calls, and the follow-up page showing a late call on the next work day."""
import itertools
from datetime import date, datetime, timedelta

import pytest

from callsight import agent_score as sc
from callsight import followups as fu
from callsight import shifts
from callsight.config import RIYADH
from callsight.db.models import CallLeg
from test_api import engine  # noqa: F401  (fixture)
from test_followups import form, mk, s, start_on, user  # noqa: F401  (s is a fixture)

TUE, WED, THU, FRI, SAT, SUN, MON = (date(2026, 12, d) for d in range(1, 8))
OLD = date(2026, 11, 29)          # before the rules start (Sunday)
_leg = itertools.count(1000)
pytestmark = pytest.mark.shifts


def at(h, m=0, day=TUE):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=RIYADH)


def test_config_file_parses():
    r = shifts.rules()
    assert r.since == date(2026, 11, 30) and r.holidays == {4}
    assert r.shifts["119"].form_due.hour == 22 and r.shifts["104"].day_end.hour == 15
    assert r.shifts["104"].days_off == {5} and not r.shifts["119"].days_off and not r.shifts["114"].days_off


# ---------- pure rules ----------

@pytest.mark.parametrize("ext,t,want", [
    ("119", at(14), at(22, 30)),                      # in his day -> 22:30 that day
    ("119", at(21, 29), at(22, 30)),
    ("119", at(21, 30), at(22, 30, WED)),             # after 21:30 -> next day 22:30
    ("119", at(22, 0, THU), at(22, 30, SAT)),         # Thursday night -> Friday is a holiday -> Saturday
    ("119", at(15, 0, FRI), at(22, 30, SAT)),         # a call on Friday -> Saturday
    ("104", at(10), at(16)),
    ("104", at(15, 31), at(16, 0, WED)),              # after 15:30 -> next day 16:00
    ("104", at(16, 0, THU), at(16, 0, SUN)),          # 104 is also off on Saturday -> Sunday
    ("104", at(10, 0, SAT), at(16, 0, SUN)),
    ("119", at(14, 0, SAT), at(22, 30, SAT)),         # Saturday is a work day for the others
    ("116", at(22, 0, THU), at(21, 30, FRI)),         # no shift: old 21:30 rule, no holiday
    ("119", at(21, 45, OLD), at(21, 30, date(2026, 11, 30))),   # before the start day: old rule
])
def test_deadline(ext, t, want):
    assert fu.after_deadline(t, ext) == want


def test_form_deadline_uses_the_call_owner(s):  # noqa: F811
    c = mk(s, "D1", at(15, 40), agent="104")
    assert fu.form_deadline(c) == at(16, 0, WED)


@pytest.mark.parametrize("ext,t,want", [
    ("119", at(12, 59), False), ("119", at(13), True), ("119", at(22, 14), True), ("119", at(22, 15), False),
    ("104", at(7, 59), False), ("104", at(8), True), ("104", at(15, 44), True), ("104", at(15, 45), False),
    ("104", at(10, 0, FRI), False), ("119", at(14, 0, FRI), False),       # holiday
    ("104", at(10, 0, SAT), False), ("119", at(14, 0, SAT), True), ("114", at(14, 0, SAT), True),   # 104 only
    ("119", at(9, 0, OLD), True), ("116", at(3), True),                   # old rule / no shift: always
])
def test_missed_counts(ext, t, want):
    assert shifts.missed_counts(ext, t) is want


def test_work_day_window():
    assert sc.window(WED, THU, "119") == (at(21, 30, TUE), at(21, 30, WED))
    assert sc.window(SUN, MON, "104") == (at(15, 30, THU), at(15, 30, SUN))   # Friday + Saturday skipped
    assert sc.window(SAT, SUN, "104") == (at(15, 30, THU), at(15, 30, THU))                 # her day off: empty
    assert sc.window(SAT, SUN, "119") == (at(21, 30, THU), at(21, 30, SAT))                 # Friday skipped
    assert sc.window(FRI, SAT, "104") == (at(15, 30, THU), at(15, 30, THU))                 # holiday: empty
    assert sc.window(date(2026, 11, 30), TUE, "104") == (at(21, 30, OLD), at(15, 30, date(2026, 11, 30)))
    assert sc.window(WED, THU) == (at(21, 30, TUE), at(21, 30, WED))                       # no ext: old


def test_page_date():
    assert shifts.page_date("119", at(21, 45)) == WED
    assert shifts.page_date("104", at(15, 40, THU)) == SUN
    assert shifts.page_date("119", at(22, 0, OLD)) == OLD             # before the start day: calendar day


# ---------- KPI score ----------

def missed(s, uid, start, number, ext):
    c = mk(s, uid, start, status="no_answer", agent=None, talk=0, number=number)
    s.add(CallLeg(id=next(_leg), call_id=c.id, uid=uid, kind="extension", start_time=start, to_number=ext,
                  disposition="NO ANSWER", raw={}))
    s.flush()
    return c


def test_score_uses_the_shift(s):  # noqa: F811
    start_on(s, date(2026, 11, 30))
    u = user(s, "ariam", ext="104")
    a1 = mk(s, "A1", at(10, 0, SUN), agent="104", talk=120)
    a2 = mk(s, "A2", at(16, 0, THU), agent="104", talk=120)        # Thu after 15:30 -> Sunday's work
    mk(s, "A3", at(15, 40, SUN), agent="104", talk=120)            # Sun after 15:30 -> Monday: left out
    form(s, a1, u, filled=at(15, 50, SUN), solved=True)             # by 16:00 -> on time
    form(s, a2, u, filled=at(17, 0, THU), solved=True)
    missed(s, "M1", at(9, 0, SUN), "0501111111", "104")             # counts
    missed(s, "M2", at(7, 30, SUN), "0502222222", "104")            # before her shift: no
    missed(s, "M3", at(15, 50, THU), "0503333333", "104")           # after 15:45: no
    missed(s, "M4", at(11, 0, FRI), "0504444444", "104")            # Friday: no
    missed(s, "M5", at(11, 0, SAT), "0505555555", "104")            # Saturday, her day off: no
    mk(s, "R1", at(14, 0, SUN), direction="outbound", agent="119", number="0501111111")   # recalled
    got = sc.compute(s, SUN, MON, ["104"], ["104", "119"], now=at(12, 0, date(2026, 12, 7)))
    a = got["agents"]["104"]
    assert (a["answered"], a["missed"], a["recalled"], a["answer_score"]) == (2, 1, 1, 100)
    assert (a["forms_due"], a["forms_on_time"], a["forms_score"]) == (2, 2, 100)


def test_late_missed_call_is_recalled_on_the_next_work_day(s):  # noqa: F811
    start_on(s, date(2026, 11, 30))
    missed(s, "M1", at(22, 0, THU), "0501111111", "119")            # 22:00 Thu: inside 22:15, Saturday's work
    mk(s, "R1", at(14, 0, SAT), direction="outbound", agent="104", number="0501111111")
    a = sc.compute(s, SAT, date(2026, 12, 6), ["119"], ["104", "119"], now=at(12, 0, date(2026, 12, 7)))
    assert (a["agents"]["119"]["missed"], a["agents"]["119"]["recalled"]) == (1, 1)


# ---------- follow-up page ----------

def test_late_call_shows_on_the_next_work_day(s):  # noqa: F811
    from callsight.api import work
    start_on(s, date(2026, 11, 30))
    mk(s, "E1", at(20, 0, THU), agent="119")
    mk(s, "L1", at(21, 45, THU), agent="119")
    s.commit()
    rows = {r.call.uid: r.as_dict(at(23, 0, THU)) for r in
            fu.rows(s, ["119"], date(2026, 11, 30), at(0, 0, THU), at(0, 0, FRI), callers=["119"])}
    assert rows["E1"]["work_day"] == THU.isoformat() and rows["L1"]["work_day"] == SAT.isoformat()
    assert rows["L1"]["deadline"] == at(22, 30, SAT).isoformat()
    assert work.WORK_DAY_SLACK >= timedelta(days=3)       # the page loads far enough back for 104: Thu -> Sun


def test_bad_config_is_refused_and_unquoted_times_work():
    with pytest.raises(ValueError):
        shifts.parse({"holidays": ["fri"]})
    with pytest.raises(ValueError):
        shifts.parse({"shifts": {"1": {"start": "08:00", "day_end": "15:30", "missed_until": "15:45",
                                       "form_due": "16:00", "days_off": ["sat"]}}})
    r = shifts.parse({"shifts": {"1": {"start": 780, "day_end": "21:30", "missed_until": "22:15", "form_due": "22:30"}}})
    assert r.shifts["1"].start.hour == 13


def test_call_across_the_day_end_stays_on_its_start_day(s):  # noqa: F811
    start_on(s, date(2026, 11, 30))
    c = mk(s, "X1", at(21, 20), agent="119", talk=1200)          # 21:20 -> 21:40
    r = fu.rows(s, ["119"], date(2026, 11, 30), at(0), at(0, 0, WED), callers=["119"])[0].as_dict(at(23))
    assert r["work_day"] == TUE.isoformat() and fu.form_deadline(c) == at(22, 30)

# Employee shifts + Friday holiday (2026-11-30)

Status: done (2026-11-30, pushed to main)

User's request (2026-11-29/30): each customer-service employee has his own shift. Calls after the end of the work day
are the next work day's work (the ticket shows on the follow-up page the next day, so the server has time to
analyse the call). Friday is a holiday. Missed calls outside the shift don't count.

## Decided with the user
| | 119 محمود هشام | 104 اريام |
|---|---|---|
| Shift start (missed calls before it don't count) | 13:00 | 08:00 |
| Work day ends (a call after it = next work day) | 21:30 | 15:30 |
| Missed calls count until | 22:15 | 15:45 |
| Every ticket of the work day is due by | 22:30 | 16:00 |

- Friday = holiday: a missed call on Friday doesn't count; work that would land on Friday moves to Saturday.
- 2026-12-12: **104 only** is also off on Saturday (`days_off` on her line in shifts.yaml): same effect as Friday, so her
  work after Thursday 15:30 moves to Sunday (due 16:00). The rest of the team works on Saturday. Counts from 30 Nov.
- Starts 30 Nov 2026; older days keep the old rules (past % unchanged).
- Other extensions (after-sales 116, new ones) keep the old rule: work day ends 21:30, no holiday.

## What changed
- `config/shifts.yaml` (the table above) + `callsight/shifts.py` (work day, deadline, missed-counts rules).
- `followups.after_deadline(t, ext)` / `form_deadline` / note deadline / forward-question reply deadline use the
  owner's shift.
- Follow-up page (`/api/followups`): items are placed on their **work day** (`work_day` field), not the calendar
  day; a call after the day end shows the next work day.
- Employee KPI %: each employee's period = his own work days; missed calls only inside the shift on work days;
  recall allowed until the end of the missed call's work day.
- KPI page texts updated. Tests: `tests/test_shifts.py`; other tests run with shifts off (`tests/conftest.py`)
  because they use the real time of day.

## Acceptance criteria
- [x] Deadlines: 119 call 21:45 → 22:30 next day; Thursday night → Saturday; 104 call 15:40 → 16:00 next day.
- [x] Missed counts only inside the shift and not on Friday.
- [x] KPI score windows per employee; hand-calculated fixture passes.
- [x] Full test suite passes (2 failures are this PC only, also on main: backup, LLM env).
- [x] Web type-check + build pass.

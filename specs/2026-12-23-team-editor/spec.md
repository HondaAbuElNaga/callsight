# Add an employee extension from the admin page (2026-12-23)

Status: done, LIVE 2026-12-23 (863e66c); approved (user 2026-12-23: "review the plan by 3 sub agents and solve any error, then go ahead")

User's request (2026-12-23): creating an agent login for 604 failed with "extension '604' is not a team extension in
teams.yaml". The user wants to do this from the admin page, not by editing files.

## Goal
The admin adds a new employee's extension (team, work hours) on the page «المستخدمون والإعدادات», then creates the
login there. No file edit, no deploy, no restart.

## Scope
**In**
- A panel «تحويلات الفريق»: list, add, change hours, undo a wrong add on the same day.
- Forms, missed calls, KPI, PDFs, ingest, follow-ups and the live board all use extensions added there.

**Out**
- **Stopping an extension later** (cut by the plan review): the team list also decides whose callbacks count, so a stop
  would lower past KPI of the other employees, hide open forms and drop retention protection. When somebody leaves,
  the admin disables the login (already on the page). A real "left the team on" date is a later feature.
- Giving a used extension to another person: an agent sees every saved call of the extension.
- New teams or queues (names are fixed in the KPI and PDF code); changing 104, 119, 114, 116 on the page
  (their hours: added by part 2).
- Team holidays; the «اسأل المشرف» extension (114); a start day other than today.

## Requirements
1. **List:** extension, name, team, start day, hours, days off, source (file or page). File rows are read-only (hours: see part 2).
2. **Add:** picked from the phone-system list (table `agent`, with names). A button asks the worker to refresh that
   list (max once per 2 minutes); the page shows the time of the last good refresh.
3. **Refused:** not in the phone system, already in a team, a queue number, unknown team, a branch supervisor's
   extension (`forward_person`), or held by any supervisor/admin login, active or not.
4. **Start day = today**, from 00:00 Riyadh. The worker loads the calls from 00:00 today only. Older calls need no form
   and are not missed calls. The page says that today counts from 00:00.
5. **Work hours:** required for customer service: start < day end <= missed until, form due >= day end, at least one
   work day a week. Buttons copy the hours of another employee. Not asked for after sales (they have no effect on 116).
   A change also applies to past days, like an edit of `shifts.yaml`; the page says so. The page reminds that a
   customer-service extension must be in the phone system's queue (abandoned queue calls count for it).
6. **Undo a wrong add:** only on the day it was added, only while no login (any role) holds it and no form is saved on
   its calls. The worker then takes its calls out of the team numbers and stops recordings not downloaded yet; what
   was already downloaded stays until an admin deletes it.
7. **Speed:** the API at once; workers and the live board within 3 minutes when no backup or report is running; no restart.
8. **Extension pickers:** new login and «تغيير التحويلة» list, for an agent, only team extensions without an active
   login of any role; the server refuses the others (409), so nobody takes over 114 by mistake.
9. **Security:** admin only and by a person: an API key gets 403 on every write route, even acting as an admin. Every
   change is in the admin log; an hours change keeps old -> new.
10. **Messages:** refusals of these routes and of the login form show in Arabic, never `HTTP 422`.
11. **Nothing changes** for the current four extensions.

## Acceptance criteria
- [x] Add 604 through the API, then creating an agent login on 604 works (refused before).
- [x] Every refusal of requirement 3, wrong hours, a second add (409).
- [x] A 604 call from today, below the ingest cursor, is loaded; yesterday's is not.
- [x] 604 before its start day: no form, no missed call; after it: both. Its hours are used in the KPI %.
- [x] Changing hours works, is logged old -> new (file extensions too since part 2).
- [x] Undo works on the same day; refused the next day, with a login, or with a saved form.
- [x] An agent login on 114 is refused while its supervisor is active.
- [x] The live service shows a 604 call after the list changes, with no restart; a missing or bad key keeps the last list.
- [x] A refresh that started before an add does not undo it.
- [x] Supervisor, agent, and an API key acting as admin get 403.
- [x] With an empty table, teams and shifts equal the config files; a KPI report reads the table at most once.
- [x] Full pytest passes; web build OK; the flow is checked in the browser.

## Part 2: hours of 104, 114, 119 on the page (user 2026-12-23, after go-live)
- «تعديل المواعيد» works for every customer-service extension, also the ones from the config files. The new hours are a
  `team_extension` row without a team (migration 0035) and win over `shifts.yaml`; saving the file's own hours again
  removes the row. Such a row never puts an extension into a team. Team, start day and undo of file extensions stay
  read-only; 116 has no hours. The confirm says from which day the KPI is judged again (`from` of shifts.yaml, or the
  start day) and that saved reports keep their numbers. The list shows the hours really used and marks changed ones.
- Known limit: new hours have no "valid from" date, so a real change of shift also re-judges the past days.
- The box «نهاية اليوم» is now «آخر وقت لمكالمات اليوم»; a refusal names the wrong box with its time.

- Review (3 agents, nothing critical / high): fixed: hours of an extension added here and later copied into the files
  looked saved but were not used; vague confirm; names in the table, help line and KPI note; rollback steps; missing
  tests. Not taken: the small race when Redis is down at the moment of undo.

## Technical approach
- `./config` is read-only in every container. New table `team_extension` (migration 0034). YAML = base, table =
  additions; YAML wins on a conflict.
- `callsight/roster.py`: reads the table, 30 s in-process copy, injectable reader (tests: empty). `app.teams()` and
  `shifts.rules()` both merge the same copy. The admin routes clear it after commit. A database error raises: dropping
  an extension silently would lose calls. The API start checks the YAML only.
- Admin routes read the table on the request's own session, under one `pg_advisory_xact_lock` shared with login
  create / change.
- `live` has no database by design: the worker writes the added extensions to a Redis key before each PBX fetch.
  `live` checks the values and always adds them to the YAML list, never replaces it and never "show every call".
- `sync_agents` reads the team list after the slow PBX calls.
- The load task runs on the `ingest` queue (one at a time, after a running ingest).
- **Rollback:** keep the 0034 + 0035 files (the table is harmless). Before older code runs: copy page-added extensions
  and hours changed on the page into the YAML files, delete the rows without a team, then `backfill`.

## Plan review (2026-12-23, 3 agents: correctness, security/operations, accuracy)
Accepted: stop / turn on again cut; start day fixed to today with an exact load window; cache design; injectable reader;
branch supervisors refused; key acting as admin refused; lock; refresh race; live fallback; Arabic messages; 114 guard;
hours check; no manual `live` restart (the deploy does it); KPI page text about 119/104 hours made general.

Known limits: an extension deleted from the phone system stays in the picker (the `agent` table is never emptied);
a report longer than 30 s may read the table twice.

## Code review (2026-12-23, 3 agents: bugs, security, accuracy)
No critical or high finding. Fixed: older calls of a new extension came in through the normal ingest and the nightly
check; undo left calls in the team numbers, also while a load was running; the list used a second connection of the
request pool; a stopped login could not let go of its extension; the command line skipped the active-login rule;
refusals were shown only at the top of the page; weak tests. Not taken: one load job per day for several adds (each
is short, admin only).

Not taken in the plan: storing queue membership (a reminder on the page is enough).

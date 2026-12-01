# 114 (Marwan) = supervisor and agent with one login (2026-12-01)

Status: done (2026-12-01, pushed to main)

User's answers (2026-12-01): shift = same as 119; start day = the go-live day (old 114 calls ignored).
Built note: the start day lives in `config/shifts.yaml` `joined:` (next to his shift, read by the same cached
loader), not in `teams.yaml`. The ask refusal needed no code: staff were already refused (403).

User's request (2026-12-01): ext 114 is Marwan (مروان). He stays the supervisor, and he also answers customer calls
like an agent. **One login does both** (user chose "Way 2"). His own calls count for **everything, like 119**.

## Goal
Marwan keeps his supervisor login (sees all calls, forwards, KPI, «اسأل المشرف» chats). On the calls that he
answered or missed himself, he works like an agent: he fills the follow-up form, adds notes, and is scored in the
employee KPI % like 119.

## Scope
**In**
- 114 joins the customer-service team (config).
- 114 gets a shift (config).
- Marwan's own calls: form, notes, student search, forward, on his supervisor login.
- Buttons «مكالماتي» (my calls) on the calls page and «متابعاتي» (my follow-ups) on the follow-ups page.
- 114 in the KPI % panel, missed calls, on-time forms, AHT, like 119.

**Out**
- A second login for Marwan (Way 1, not chosen).
- Other supervisors or admins: they stay "watch only".
- Changing roles or permissions of anyone else.
- Old calls of 114 from before the start day (see R2).

## Requirements
1. **Team:** `config/teams.yaml`: `"114"` is added to `customer_service.extensions` (stays in `supervisors` too).
   From then on, calls that ring 114 are saved, shown on the live board, and count for 114.
2. **Start day:** 114 counts only from the day this goes live (`config/shifts.yaml` `joined: {"114": <date>}`).
   Older calls of 114 that are already saved don't become late forms or missed calls (no sudden red numbers).
3. **Shift:** `config/shifts.yaml` gets a line for 114 (default = same as 119: start 13:00, work day ends 21:30,
   missed until 22:15, forms due 22:30; Friday holiday).
4. **Form on his own calls:** when Marwan opens a call where the agent is 114, he sees the same form, note box,
   student search and forward as an agent. On other agents' calls he still only watches (as today).
5. **No asking himself:** the «اسأل المشرف» button does not show on his own calls (the question would go to 114 =
   himself). Other agents still ask him.
6. **«مكالماتي»:** a button on the calls page for a supervisor who has a team ext: shows only his calls (agent
   filter = his ext). Press again = all calls.
7. **«متابعاتي»:** same on the follow-ups page: counters and list for his ext only.
8. **KPI:** 114 appears in the employee KPI % panel, the agents table and the PDFs, like 119.
9. **Nothing changes for others:** 104/119/116 agents, the admin, and supervisors without a team ext see the same as
   before.

## Acceptance criteria
- [x] Test: a supervisor with ext 114 (114 in the team) saves the form and a note on a 114 call, with the agent's
  locks there (callback passed → 403); on a 119 call he only watches in the page (the server still lets staff fix
  any form, as before this spec).
- [x] Test: a 114 call from before the start day needs no form and is not a missed call; one from after needs both.
- [x] Test: 114 missed calls count only inside his shift; Friday doesn't count.
- [x] Test: `/api/calls/{id}/ask` on his own call is refused; an agent on 119 can still ask 114.
- [x] Test: the KPI % panel lists 114 next to 104/119.
- [x] Test: the follow-ups list with agent=114 for the supervisor shows only 114 items.
- [ ] Web build OK; in the browser the 114 login shows the form on a 114 call and «مكالماتي» / «متابعاتي» work.
- [x] Full pytest passes; agents 104/119 tests unchanged.

## Technical approach
- Config only for R1–R3: `teams.yaml` (+ new `joined` map read in `callsight/config.py`), `shifts.yaml`.
  The form rule (`followups.needed_conditions`), missed calls and KPI read the team list, so 114 counts with no
  code change there, except the start-day check (R2).
- Server already lets staff save forms (`api/work.py`). Change: the form payload says `mine: true` when the call's
  agent = the user's ext, and `ask` is refused when the asker is the 114 user himself.
- Web: `WorkPanels.tsx` uses `worker = !staff || view.mine` instead of `!staff` for the form, notes, student search;
  AskBox only for `!staff`. `CallsPage.tsx` / `FollowupsPage.tsx`: the «مكالماتي» / «متابعاتي» button sets the
  existing agent filter to `me.ext`.
- After deploy: restart the `live` service (it reads `teams.yaml` only at start).
- **Risk:** Marwan's calls start being saved and analysed (more GPU time, small). His transfers between 114 and
  119 count the way they do between 104 and 119 today.

## Open questions (my recommendation first)
1. Marwan's shift: **same as 119 (13:00–21:30)**, or other hours?
2. Start day: **the day it goes live** (old 114 calls ignored), or also load the last 7 days?

## Review (2026-12-01, 3 agents) → fixed
- One server rule `works_as_agent` (api/work.py): a staff account is a call's agent only when his ext is a team ext
  that no active agent account holds; the admin page refuses a supervisor on an agent's ext (security).
- His own calls follow the agent's locks (form deadline, passed callback); others' forms: supervisor override as before.
- His note on his own forwarded call is written on the ticket, like an agent's.
- KPI agents table / PDFs / one-agent days also start on the joined day (kpi.compute), repeats before it unattributed.

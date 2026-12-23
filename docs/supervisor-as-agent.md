# One login, two jobs: a supervisor who is also an agent

Spec: `specs/2026-12-01-supervisor-agent/`. Case: ext **114 = Marwan (مروان)**. He is the supervisor, and he also
answers customer calls like the agents on 104/119. He has **one login** that does both jobs.

This file explains how it works, so the same idea can be reused in another project.

## 1. The idea in one sentence

Keep **one role per account** (`admin` / `supervisor` / `agent`), and decide the agent part **per call**, not per
account: *"is this call answered by the user's own extension?"* If it is, the user is the agent of that call, whatever
his role.

The other options were rejected:

| Option | Why not |
|---|---|
| Two accounts (supervisor + agent on the same ext) | Simple, but he must log out and in all day. The user wanted one login. |
| Many roles per account (`roles: [supervisor, agent]`) | Every permission check in the code would change. Big risk, big review. |
| **Per-call "mine" check (chosen)** | Small change. The role stays as it is, and the agent part comes from data the call already has. |

## 2. The 4 parts that make it work

### Part 1: put his extension in the team (config, no code)

`config/teams.yaml`:

```yaml
teams:
  customer_service:
    extensions: ["104", "119", "114"]   # 114 added
supervisors: ["114"]                    # he stays a supervisor
```

The whole system already asks *"is this ext in the team?"*: saving calls from the phone system, the live board,
follow-up forms, missed calls, the KPI %. Adding 114 to the list turns all of these on for him. No code is needed for
this part.

### Part 2: give him a shift and a start day (config + small code)

`config/shifts.yaml` (hours changed later on the admin page, «تعديل المواعيد», win over this file):

```yaml
shifts:
  "114": {start: "13:00", day_end: "21:30", missed_until: "22:15", form_due: "22:30"}   # same as 119
joined:
  "114": 2026-12-02     # he counts only from this day
```

**Why a start day?** Some calls of 114 were already saved in the database (calls that also touched 104/119 or the
queue). Without a start day, those old calls would suddenly need forms that are already "late", and old unanswered
calls would count as "missed". Then his first KPI % would be red for no reason.

The code puts the start day in **one small function** and uses it in 3 places:

| Where | What it does |
|---|---|
| `shifts.joined_at(ext)` | Gives back 00:00 Riyadh on his `joined` day (None for everyone else). |
| `followups.needed_conditions()` / `is_needed()` | A call before that day needs no form. This is SQL: `NOT (agent_ext = '114' AND start_time < joined)`. |
| `shifts.missed_counts()` | An unanswered call before that day is not "missed". |
| `agent_score.window()` | His KPI % period starts at that day at the earliest. |
| `kpi.compute()` | The agents table on the KPI page and in the PDFs (calls, AHT, missed rings, repeats) starts there too. |

### Part 3: the server decides "this call is yours" (`works_as_agent`)

`callsight/api/work.py`:

```python
def works_as_agent(s, user, c) -> bool:
    if user.ext is None or c.agent_ext != user.ext:
        return False
    if not staff(user):
        return True
    # staff: only on a team ext that no active agent account holds
    return user.ext in team_exts and no_active_agent_on(user.ext)
```

The form payload sends it as `mine`. Then:

- **Agent locks on his own calls:** `may_edit(..., mine)`. On his own call he gets the same locks as an agent:
  after the form deadline, or once the callback time has passed, he can't change the form. Before this spec staff
  could save any form, and they still can on **other** agents' calls (a supervisor may fix a form), so his own
  missed callbacks can't disappear.
- **Answers and notes on a forwarded ticket** were "agent role only". Now they are "the call's own agent", which
  includes a supervisor on his own call (`followups.add_note(as_agent=...)`). On anyone else's
  call it is still 403 / not written to the ticket.
- «اسأل المشرف» stays agent-role only. Marwan never asks himself, and agents still ask him.
- **Safety (security review):** a staff account must never act as a *real* agent. If a supervisor is given 119's
  ext by mistake, `works_as_agent` is false (an agent holds 119), and the admin page refuses to save it (409).
- `user.ext is None`: an admin without an extension never matches a call that has no extension.

### Part 4: the web page uses `mine`

`web/src/WorkPanels.tsx`:

```tsx
const staffRole = me.role === "admin" || me.role === "supervisor";
const staff = staffRole && !(view?.needed && view.mine);   // his own call -> agent screen
```

Every place that showed "watch only" for staff now uses `staff`, so on his own call he gets the full agent screen:
the form, the note box, the student search and the answer box. The «اسأل المشرف» box checks `staffRole`, so he never
sees it.

The «مكالماتي» (calls page) and «متابعاتي» (follow-ups page) buttons set the existing **agent filter** to `me.ext`.
They show only when his ext is in the team list (`/api/agents`). No new API route was needed.

## 3. Reusing this in another project: checklist

1. Keep one role per account. Give the account an **extension / employee id** that is the same id the work items
   carry (here `call.agent_ext`).
2. Put that id in the same "team" list the agents are in, so every agent feature (counting, deadlines, scores) sees
   him with no new code.
3. Add a **start date** for that id, and check it wherever old data could suddenly count against him (deadlines,
   missed items, scores).
4. In the API, one function decides `mine = user.id_on_item == user.own_id` (never when the id is empty; for staff,
   never when a real agent account holds that id). Use it everywhere an "agent only" rule is checked.
5. Loosen only the **"agent only"** rules, and only to "own item" for staff. Keep "watch only" on everyone else's items.
   On his own items, apply the agent's locks too, so his own score stays fair.
6. Hide actions that make no sense for him (here: asking the supervisor = himself).
7. In the UI: `isWorker = !isStaff || item.mine`. Add a "mine" quick filter that reuses the existing person filter.
8. Tests: own item works; colleague's item is still watch-only; admin without id never "mine"; old items before the
   start date don't count; other agents unchanged.

## 4. Going live (this project)

1. Set `joined: "114":` in `config/shifts.yaml` to the go-live day, then push to `main` (= deploy).
2. GitHub → Actions → **Server task** → `sync-agents`, so 114 shows in the employee lists now and not after the
   03:00 nightly job.
3. The `live` service restarts with the deploy (it reads `teams.yaml` only when it starts).
4. Test: log in as 114, open one of his own calls (form shows), open a 119 call (watch only), and try
   «مكالماتي» / «متابعاتي».

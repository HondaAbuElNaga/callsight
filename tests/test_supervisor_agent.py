"""Spec 2026-12-01-supervisor-agent: ext 114 (Marwan) is the supervisor AND a customer-service agent with one login.
His own calls get the agent's form (mine=true), forward answers, KPI % and missed calls, but only from his
`joined` day (config/shifts.yaml); on others' calls he only watches, as before."""
from datetime import date, datetime, timedelta, timezone

import pytest

import test_agent_supervisor_api as asa
from callsight import agent_score as sc
from callsight import followups as fu
from callsight import shifts
from callsight.config import RIYADH
from callsight.db.models import Call
from callsight.ingest.classify import TeamConfig
from test_agent_supervisor_api import env, login, switch_on  # noqa: F401  (env is a fixture)
from test_api import engine  # noqa: F401
from test_followups import mk, s, start_on, user  # noqa: F401  (s is a fixture)
from test_forward_d2 import fs  # noqa: F401  (fixture)
from test_shifts import THU, TUE, WED, at, missed

TEAM114 = TeamConfig(ext_team={"104": "customer_service", "119": "customer_service", "114": "customer_service",
                               "116": "after_sales"}, queue_team={"6401": "customer_service"})
JOINED = date(2026, 12, 2)            # Wednesday


def _joined(monkeypatch, day=JOINED, ext="114"):
    r = shifts.rules()
    monkeypatch.setattr(shifts, "rules", lambda: shifts.Rules(r.since, r.holidays, r.shifts, {ext: day}))


# ---------- config ----------

@pytest.mark.shifts
def test_config_has_114_in_the_team_with_a_shift_and_a_start_day():
    from callsight.config import ROOT, load_teams
    t = load_teams(ROOT / "config" / "teams.yaml")
    assert t.ext_team["114"] == "customer_service"
    r = shifts.rules()
    assert r.shifts["114"] == r.shifts["119"]                 # same hours as 119 (user 2026-12-01)
    assert isinstance(r.joined["114"], date)
    assert shifts.parse({"joined": {"114": "2026-12-02"}}).joined == {"114": JOINED}


# ---------- start day: forms, missed calls, KPI ----------

@pytest.mark.shifts
def test_calls_before_the_start_day_need_no_form(s, monkeypatch):  # noqa: F811
    _joined(monkeypatch)
    start_on(s, date(2026, 11, 30))
    old = mk(s, "O1", at(14, 0, TUE), agent="114")
    new = mk(s, "N1", at(14, 0, WED), agent="114")
    other = mk(s, "X1", at(14, 0, TUE), agent="119")        # 119 is not affected
    exts = ["104", "114", "119"]
    st = date(2026, 11, 30)
    assert not fu.is_needed(old, exts, st) and fu.is_needed(new, exts, st) and fu.is_needed(other, exts, st)
    got = {r.call.uid for r in fu.rows(s, exts, st, at(0, 0, TUE), at(0, 0, THU), callers=exts)}
    assert got == {"N1", "X1"}


@pytest.mark.shifts
def test_missed_calls_count_from_the_start_day_and_inside_the_shift(monkeypatch):
    _joined(monkeypatch)
    assert shifts.missed_counts("114", at(14, 0, TUE)) is False         # before he joined
    assert shifts.missed_counts("114", at(14, 0, WED)) is True          # in his shift
    assert shifts.missed_counts("114", at(12, 0, WED)) is False         # before 13:00
    assert shifts.missed_counts("114", at(14, 0, date(2026, 12, 4))) is False   # Friday
    assert shifts.missed_counts("119", at(14, 0, TUE)) is True          # others unchanged


@pytest.mark.shifts
def test_kpi_starts_on_the_start_day(s, monkeypatch):  # noqa: F811
    _joined(monkeypatch)
    start_on(s, date(2026, 11, 30))
    assert sc.window(TUE, THU, "114") == (datetime(2026, 12, 2, tzinfo=RIYADH), at(21, 30, WED))
    assert sc.window(date(2026, 11, 30), TUE, "114")[0] == sc.window(date(2026, 11, 30), TUE, "114")[1]   # empty
    assert sc.window(TUE, THU, "119") == (at(21, 30, date(2026, 11, 30)), at(21, 30, WED))
    mk(s, "O1", at(14, 0, TUE), agent="114", talk=1500)           # before: neither answered nor AHT
    missed(s, "M0", at(14, 0, TUE), "0501111111", "114")           # before: not missed
    mk(s, "N1", at(14, 0, WED), agent="114", talk=120)
    missed(s, "M1", at(15, 0, WED), "0502222222", "114")
    got = sc.compute(s, TUE, THU, ["114"], ["104", "114", "119"], now=at(12, 0, date(2026, 12, 7)))
    a = got["agents"]["114"]
    assert (a["answered"], a["missed"], a["aht"]) == (1, 1, 120.0)


# ---------- API: one login, supervisor + agent ----------

@pytest.fixture
def env114(env, monkeypatch):  # noqa: F811
    """The shared API fixture with 114 in the team and one answered call of 114 ('mine')."""
    client, Session, ids, *rest = env
    monkeypatch.setattr(asa, "TEAM", TEAM114)             # the app reads teams=lambda: TEAM at request time
    monkeypatch.setattr(shifts, "rules", lambda: shifts.Rules(None, frozenset(), {}))
    with Session() as ses:
        o = ses.get(Call, ids["own"])
        c = Call(uid="mine", direction="inbound", entry="queue", customer_number="0507654321",
                 team="customer_service", agent_ext="114", start_time=o.start_time, end_time=o.end_time,
                 talk_seconds=100, total_seconds=180, status="answered", recording_status="none")
        ses.add(c)
        ses.commit()
        ids["mine"] = c.id
    switch_on(client)
    return client, Session, ids, *rest


def _form():
    return {"what_happened": "سأل عن موعد الاختبار", "solved": True, "priority": "low"}


def test_114_fills_his_own_form_and_only_watches_others(env114):
    client, _, ids, *_ = env114
    login(client, "boss")
    v = client.get(f"/api/calls/{ids['mine']}/followup").json()
    assert v["needed"] and v["mine"] is True and v["can_edit"]
    assert client.get(f"/api/calls/{ids['own']}/followup").json()["mine"] is False      # 119's call: watch
    r = client.put(f"/api/calls/{ids['mine']}/followup", json=_form())
    assert r.status_code == 200, r.text
    assert r.json()["history"]


def test_agents_and_admin_are_unchanged(env114):
    client, _, ids, *_ = env114
    login(client, "ali")
    assert client.get(f"/api/calls/{ids['mine']}/followup").status_code == 404    # 114's call is not his
    assert client.get(f"/api/calls/{ids['own']}/followup").json()["mine"] is True
    login(client, "root")                                                         # admin, no ext: never "mine"
    assert client.get(f"/api/calls/{ids['mine']}/followup").json()["mine"] is False


def test_forward_answer_only_on_his_own_call(env114):
    client, _, ids, *_ = env114
    login(client, "boss")
    r = client.post(f"/api/calls/{ids['own']}/forward/messages", json={"kind": "seen"})
    assert r.status_code == 403                                  # 119's call: the agent answers
    r = client.post(f"/api/calls/{ids['mine']}/forward/messages", json={"kind": "seen"})
    assert r.status_code == 409                                  # his call: allowed, but no ticket here
    login(client, "root")
    assert client.post(f"/api/calls/{ids['mine']}/forward/messages", json={"kind": "seen"}).status_code == 403


def test_114_never_asks_himself_and_agents_still_ask_him(env114):
    client, _, ids, *_ = env114
    login(client, "boss")
    assert client.post(f"/api/calls/{ids['mine']}/ask", json={"text": "سؤال"}).status_code == 403
    login(client, "ali")
    r = client.post(f"/api/calls/{ids['own']}/ask", json={"text": "كيف أعبئ النموذج؟"})
    assert r.status_code == 200 and r.json()["from"] == "boss"


def test_my_followups_filter_shows_only_114(env114):
    client, _, ids, *_ = env114
    login(client, "boss")
    day = (datetime.now(timezone.utc) - timedelta(minutes=30)).astimezone(RIYADH).date().isoformat()
    q = f"from={day}&to={day}&state="
    allv = client.get(f"/api/followups?{q}").json()
    mine = client.get(f"/api/followups?{q}&agent=114").json()
    assert {i["call_id"] for i in mine["items"]} == {ids["mine"]}
    assert ids["mine"] in {i["call_id"] for i in allv["items"]} and len(allv["items"]) > 1


# ---------- review fixes (2026-12-01) ----------

def test_supervisor_still_fixes_others_forms_but_his_own_follow_agent_locks(env114):
    """Staff may fix any agent's form (as before this spec); on his OWN call 114 gets the agent's locks."""
    client, Session, ids, *_ = env114
    login(client, "boss")
    assert client.put(f"/api/calls/{ids['own']}/followup", json=_form()).status_code == 200    # 119's: override
    late = {"what_happened": "سيرسل الإيصال", "solved": False, "priority": "medium", "responsible_kind": "user",
            "responsible_user_id": asa.boss_id(Session)}
    assert client.put(f"/api/calls/{ids['mine']}/followup", json=late).status_code == 200
    asa.old_times(Session, ids["mine"], minutes=-60)            # his callback time passed an hour ago
    r = client.put(f"/api/calls/{ids['mine']}/followup", json=late)
    assert r.status_code == 403 and "callback" in r.json()["detail"]
    assert client.get(f"/api/calls/{ids['mine']}/followup").json()["can_edit"] is False


def test_a_supervisor_on_an_agents_ext_is_never_that_agent(env114):
    """Security review: a staff account given 119's ext (an agent holds it) must not act as 119."""
    client, Session, ids, *_ = env114
    from callsight.api import auth
    with Session() as ses:
        auth.create_user(ses, "boss119", asa.PASSWORD, "supervisor", "119")
    login(client, "boss119")
    assert client.get(f"/api/calls/{ids['own']}/followup").json()["mine"] is False
    assert client.post(f"/api/calls/{ids['own']}/forward/messages", json={"kind": "seen"}).status_code == 403
    login(client, "root")
    r = client.post("/api/admin/users", json={"username": "nour", "role": "supervisor", "ext": "119"})
    assert r.status_code == 409
    assert client.post("/api/admin/users", json={"username": "nour", "role": "supervisor", "ext": "120"}).status_code == 200


def test_his_note_on_his_forwarded_call_goes_on_the_ticket(fs):  # noqa: F811
    from sqlalchemy import select
    from callsight.db.models import ForwardMessage
    from test_followups import at as fat
    from test_forward_d2 import sent_form
    ses, path = fs
    c, _ = sent_form(ses, path, forwarded=fat(11))
    c.agent_ext = "114"
    ses.flush()
    marwan = user(ses, "marwan", "supervisor", "114")
    data = {"round": 2, "what_happened": "العميل أرسل الإيصال", "solved": False, "responsible_kind": "forward",
            "expected_at": fat(15)}
    fu.add_note(ses, c, data, marwan, ["104", "114", "119", "116"], now=fat(12), as_agent=True)
    m = ses.scalars(select(ForwardMessage).where(ForwardMessage.call_id == c.id)).one()
    assert (m.kind, m.created_by) == ("note", marwan.id)


@pytest.mark.shifts
def test_kpi_page_lists_114_and_its_tables_start_on_the_joined_day(s, monkeypatch):  # noqa: F811
    from callsight import kpi
    from callsight.kpi import Period
    _joined(monkeypatch)
    start_on(s, date(2026, 11, 30))
    mk(s, "O1", at(14, 0, TUE), agent="114", talk=1500)           # before he joined
    missed(s, "M0", at(14, 0, TUE), "0501111111", "114")
    mk(s, "N1", at(14, 0, WED), agent="114", talk=120)
    mk(s, "Y1", at(14, 0, TUE), agent="119", talk=60)
    s.commit()
    rep = kpi.report(s, Period("range", TUE, THU), TEAM114, now=at(12, 0, date(2026, 12, 7)), with_agent_score=True)
    assert {"104", "114", "119"} <= set(rep["agent_score"]["agents"])
    row = {r["ext"]: r for r in rep["agents"]}["114"]
    assert (row["calls"], row["missed_rings"], row["aht"]) == (1, 0, 120.0)
    assert {r["ext"]: r for r in rep["agents"]}["119"]["calls"] == 1
    one = kpi.compute(s, TUE, THU, teams=TEAM114, agent="114")
    assert sum(d["answered"] for d in one["days"]) == 1

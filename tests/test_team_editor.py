"""The admin adds an employee extension on the web page (spec 2026-12-23-team-editor)."""
import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

import test_live_board as lb
import test_service as ts
from callsight import agent_score, followups as fu, kpi, roster, shifts
from callsight.api import auth
from callsight.api.main import ApiConfig, create_app
from callsight.config import RIYADH, load_teams, ROOT
from callsight.db.models import (AdminLog, Agent, AppUser, Call, CallFollowup, CallLeg, ForwardPerson, Queue,
                                 TeamExtension)
from callsight.ingest import service
from callsight.ingest.classify import TeamConfig, to_number
from callsight.live.events import CallState, Member
from callsight.live.state import LiveState
from fastapi.testclient import TestClient
from live_fakes import FakeRedis
from test_agent_supervisor_api import env, login  # noqa: F401
from test_api import SECRET, TEAM, engine  # noqa: F401
from test_erp_api import h, make_key

HOURS = {"start": "13:00", "day_end": "21:30", "missed_until": "22:15", "form_due": "22:30", "days_off": ["saturday"]}
BODY = {"ext": "604", "team": "customer_service", "hours": HOURS}


@pytest.fixture
def web(env, tmp_path, monkeypatch):  # noqa: F811
    _, Session, ids, *_ = env
    with Session() as s:
        s.execute(text("TRUNCATE team_extension, forward_person, queue RESTART IDENTITY CASCADE"))
        s.add_all([Agent(ext=e, name=f"n{e}") for e in ("604", "605", "601", "6401", "300", "114")])
        s.add_all([ForwardPerson(branch="b", name="x", ext="601"), Queue(number="6500", name="q")])
        s.add(Agent(ext="6500", name="q"))
        s.commit()

    def source():
        with Session() as s:
            return roster.read(s)
    monkeypatch.setattr(roster, "source", source)
    roster.clear()
    jobs = []
    cfg = ApiConfig(
        secret=SECRET, audio_dir=tmp_path, teams=lambda: roster.merge_teams(TEAM, roster.rows()),
        file_teams=lambda: TEAM, team_job=lambda k, d, again, ext: jobs.append((k, d, again)) or True)
    client = TestClient(create_app(Session, cfg))
    login(client, "root")
    yield SimpleNamespace(c=client, cfg=cfg, S=Session, jobs=jobs, ids=ids)
    with Session() as s:
        s.execute(text("TRUNCATE team_extension"))
        s.commit()


def riyadh_today() -> date:
    return datetime.now(RIYADH).date()


def test_add_then_create_the_login(web):
    login_604 = {"username": "new", "role": "agent", "ext": "604"}
    r = web.c.post("/api/admin/users", json=login_604)
    assert r.status_code == 422 and "تحويلات الفريق" in r.json()["detail"]
    assert "604" in [p["ext"] for p in web.c.get("/api/admin/team").json()["phones"]]
    assert web.c.post("/api/admin/team", json=BODY).json() == {"ext": "604", "loading": True}
    assert web.jobs == [("load", riyadh_today(), False)]
    page = web.c.get("/api/admin/team").json()
    row = next(x for x in page["rows"] if x["ext"] == "604")
    assert row["page"] and row["today"] and row["hours"] == HOURS and row["joined"] == riyadh_today().isoformat()
    assert not next(x for x in page["rows"] if x["ext"] == "119")["page"]
    assert "604" not in [p["ext"] for p in page["phones"]]
    assert web.c.post("/api/admin/users", json=login_604).status_code == 200
    assert "604" in roster.merge_teams(TEAM, roster.rows()).ext_team
    with web.S() as s:
        a = s.get(Agent, "604")
        assert a.in_team and a.team == "customer_service"
        assert s.scalar(select(AdminLog.target).where(AdminLog.action == "team_add")).startswith("604 customer_service")


@pytest.mark.parametrize("change,code", [
    ({"ext": "119"}, 409), ({"ext": "999"}, 422), ({"ext": "6401"}, 422), ({"ext": "6500"}, 422), ({"ext": "601"}, 409),
    ({"ext": "114"}, 409), ({"ext": "60x"}, 422), ({"ext": "٦٠٤"}, 422), ({"team": "sales"}, 422), ({"hours": None}, 422),
    ({"hours": {**HOURS, "start": "9:00"}}, 422), ({"hours": {**HOURS, "start": "22:00"}}, 422),
    ({"hours": {**HOURS, "form_due": "14:00"}}, 422), ({"hours": {**HOURS, "days_off": ["sat"]}}, 422),
    ({"hours": {**HOURS, "days_off": [d for d in shifts.WEEKDAYS if d != "friday"]}}, 422)])
def test_refusals_are_arabic_text(web, change, code):
    r = web.c.post("/api/admin/team", json={**BODY, **change})
    assert r.status_code == code and any("\u0600" <= ch <= "\u06ff" for ch in r.json()["detail"])
    assert web.jobs == []


def test_disabled_supervisor_on_the_extension_blocks_it_and_second_add(web):
    r = web.c.post("/api/admin/users", json={"username": "sup", "role": "supervisor", "ext": "605"})
    web.c.patch(f"/api/admin/users/{r.json()['id']}", json={"active": False})
    assert web.c.post("/api/admin/team", json={**BODY, "ext": "605"}).status_code == 409
    assert web.c.post("/api/admin/team", json=BODY).status_code == 200
    assert web.c.post("/api/admin/team", json=BODY).status_code == 409


def test_agent_login_cannot_take_an_active_supervisors_extension(web, tmp_path):
    team = TeamConfig(ext_team={**TEAM.ext_team, "114": "customer_service"}, queue_team=TEAM.queue_team)
    c = TestClient(create_app(web.S, ApiConfig(secret=SECRET, audio_dir=tmp_path, teams=lambda: team)))
    login(c, "root")
    r = c.post("/api/admin/users", json={"username": "x114", "role": "agent", "ext": "114"})
    assert r.status_code == 409 and "boss" in r.json()["detail"]


def test_only_a_person_who_is_admin(web):
    key = make_key(web.c)
    calls = [("POST", "/api/admin/team", BODY), ("PUT", "/api/admin/team/604/hours", HOURS),
             ("DELETE", "/api/admin/team/604", None), ("POST", "/api/admin/team/refresh", None),
             ("POST", "/api/admin/team/604/load", None)]
    for m, url, body in calls:
        assert web.c.request(m, url, json=body, headers=h(key, "root")).status_code == 403
    for user in ("boss", "ali"):
        login(web.c, user)
        assert web.c.get("/api/admin/team").status_code == 403
        for m, url, body in calls:
            assert web.c.request(m, url, json=body).status_code == 403


def test_hours_change_is_logged_old_to_new(web):
    web.c.post("/api/admin/team", json=BODY)
    new = {**HOURS, "start": "08:00", "days_off": []}
    assert web.c.put("/api/admin/team/604/hours", json=new).status_code == 200
    assert web.c.put("/api/admin/team/116/hours", json=new).status_code == 422      # after sales: no hours
    assert web.c.put("/api/admin/team/605/hours", json=new).status_code == 404      # not in the team
    with web.S() as s:
        why = s.scalar(select(AdminLog.reason).where(AdminLog.action == "team_hours"))
    assert why == "13:00-21:30/22:15/22:30 off:sat -> 08:00-21:30/22:15/22:30 off:-"
    assert shifts.parse_shift("604", roster.rows()[0].hours).start.hour == 8      # the shared copy was cleared


@pytest.mark.shifts
def test_hours_of_a_file_extension(web):
    def row():
        return next(x for x in web.c.get("/api/admin/team").json()["rows"] if x["ext"] == "119")
    t = datetime(2026, 12, 22, 12, 30, tzinfo=RIYADH)
    first, live_before = row(), roster.merge_teams(TEAM, roster.rows())
    assert first["can_edit"] and first["hours"]["start"] == "13:00" and not shifts.missed_counts("119", t)
    new = {**first["hours"], "start": "12:00", "days_off": ["sunday"]}
    assert web.c.put("/api/admin/team/119/hours", json=new).status_code == 200
    assert row()["changed"] and not first["changed"] and row()["hours_since"] == "2026-11-30"
    assert row()["hours"] == new and row()["joined"] == first["joined"] and not row()["page"]
    assert shifts.missed_counts("119", t) and shifts.joined_at("119") is None       # the new hours, no start day
    assert shifts.rules().shifts["104"] == shifts.file_rules().shifts["104"]
    assert roster.merge_teams(TEAM, roster.rows()) == live_before
    redis = FakeRedis()
    roster.publish(redis, roster.rows())
    assert redis.get(roster.LIVE_KEY) == "{}"
    # a hours-only row never puts an extension into a team, nor can it be undone or loaded like an added one
    assert "119" not in roster.merge_teams(TeamConfig(ext_team={"104": "customer_service"}), roster.rows()).ext_team
    assert web.c.delete("/api/admin/team/119").status_code == 404
    assert web.c.post("/api/admin/team/119/load").status_code == 404
    assert web.c.put("/api/admin/team/119/hours", json={**new, "start": "11:00"}).status_code == 200
    assert web.c.put("/api/admin/team/119/hours", json=first["hours"]).status_code == 200    # back to the file's
    with web.S() as s:
        assert s.get(TeamExtension, "119") is None
        assert len(s.scalars(select(AdminLog).where(AdminLog.action == "team_hours")).all()) == 3
    assert not shifts.missed_counts("119", t)


@pytest.mark.shifts
def test_new_hours_keep_the_start_day():
    base = shifts.file_rules()
    got = roster.merge_rules(base, [roster.Row("114", None, None, {**HOURS, "start": "12:00"})])
    assert got.joined == base.joined and got.joined["114"] == date(2026, 12, 2) and got.shifts["114"].start.hour == 12


def test_undo_without_the_queue_still_takes_the_calls_out(web, monkeypatch):
    web.c.post("/api/admin/team", json=BODY)
    run_job(monkeypatch, web, "load_team_day", riyadh_today().isoformat(), pbx=ts.FakePbx(_day_rows()))
    with web.S() as s:
        c = s.scalars(select(Call).join(CallLeg).where(CallLeg.to_number == "604")).first() or \
            s.scalars(select(Call).join(CallLeg).where(CallLeg.from_number == "604")).first()
        cid = c.id
        assert c.team == "customer_service"

    def down(*a):
        raise ConnectionError("redis")
    object.__setattr__(web.cfg, "team_job", down)         # frozen config; a new one per test
    assert web.c.delete("/api/admin/team/604").status_code == 200
    with web.S() as s:
        assert s.get(Call, cid).team is None


@pytest.mark.shifts
def test_an_added_extension_later_copied_into_the_files(web):
    """The files win; hours saved on the page after that must really apply, not only look saved."""
    def row():
        return next(x for x in web.c.get("/api/admin/team").json()["rows"] if x["ext"] == "119")
    file_hours = row()["hours"]
    with web.S() as s:
        s.add(TeamExtension(ext="119", team="customer_service", joined=date(2026, 12, 1), hours=HOURS))
        s.commit()
    roster.clear()
    assert row()["hours"] == file_hours and not row()["changed"]
    new = {**file_hours, "start": "12:00"}
    assert web.c.put("/api/admin/team/119/hours", json=new).status_code == 200
    assert row()["hours"] == new and shifts.rules().shifts["119"].start.hour == 12
    with web.S() as s:
        assert s.get(TeamExtension, "119").team is None


def test_refusal_names_the_wrong_box(web):
    r = web.c.post("/api/admin/team", json={**BODY, "hours": {**HOURS, "start": "08:00", "day_end": "16:00",
                                                              "missed_until": "15:30", "form_due": "16:00"}})
    assert r.status_code == 422 and "الفائتة» (15:30)" in r.json()["detail"] and "(16:00)" in r.json()["detail"]


def test_add_after_the_file_dropped_the_extension(web):
    with web.S() as s:
        s.add(TeamExtension(ext="604", hours=HOURS))         # hours left from when 604 was in the file
        s.commit()
    assert web.c.post("/api/admin/team", json=BODY).status_code == 200
    with web.S() as s:
        assert s.get(TeamExtension, "604").team == "customer_service"


def test_undo_only_on_the_same_day_without_login_or_forms(web):
    def undo():
        return web.c.delete("/api/admin/team/604").status_code
    assert undo() == 404 and web.c.delete("/api/admin/team/119").status_code == 404
    web.c.post("/api/admin/team", json=BODY)
    uid = web.c.post("/api/admin/users", json={"username": "new", "role": "agent", "ext": "604"}).json()["id"]
    assert undo() == 409
    web.c.patch(f"/api/admin/users/{uid}", json={"active": False})
    assert undo() == 409                                   # a disabled login still holds the extension
    with web.S() as s:
        assert s.get(AppUser, uid).ext == "604"
    r = web.c.patch(f"/api/admin/users/{uid}", json={"clear_ext": True})      # a stopped login may let go of it
    assert r.status_code == 200 and r.json()["ext"] is None
    assert web.c.patch(f"/api/admin/users/{uid}", json={"active": True}).status_code == 422     # not without one
    with web.S() as s:
        s.add(CallFollowup(call_id=web.ids["own"], owner_ext="604", filled_by=uid, no_followup=True,
                           first_filled_at=datetime.now(RIYADH), updated_at=datetime.now(RIYADH), updated_by=uid))
        s.commit()
    assert undo() == 409                                   # a saved form
    with web.S() as s:
        s.execute(text("DELETE FROM call_followup"))
        s.get(TeamExtension, "604").joined = riyadh_today() - timedelta(days=1)
        s.commit()
    assert undo() == 409                                   # the next day
    with web.S() as s:
        s.get(TeamExtension, "604").joined = riyadh_today()
        s.commit()
    assert undo() == 200
    with web.S() as s:
        assert not s.get(Agent, "604").in_team
    assert "604" in [p["ext"] for p in web.c.get("/api/admin/team").json()["phones"]]


def _day_rows():
    now, midnight = datetime.now(RIYADH), datetime.combine(riyadh_today(), datetime.min.time(), RIYADH)
    base = next(r for r in ts.ALL_ROWS if ts.leg_kind(r) == "extension" and r.get("record_file"))

    def row(i, uid, when, ext):
        r = json.loads(json.dumps(base).replace(f"<{to_number(base)}>", f"<{ext}>"))
        return {**r, "id": i, "uid": uid, "timestamp": int(when.timestamp()), "call_from_number": "0501112233",
                "call_to_number": ext, "record_file": f"{uid}.wav"}
    just_after = min(now, midnight + timedelta(seconds=1))
    return [row(900001, "Y604", midnight - timedelta(minutes=5), "604"), row(900002, "T604", just_after, "604"),
            row(900003, "Y119", midnight - timedelta(minutes=5), "119")]


def run_job(monkeypatch, web, name, *args, pbx=None):
    """The real worker task on the test database, with a fake phone system and Redis."""
    from callsight import app as wiring, jobs
    redis = FakeRedis()
    monkeypatch.setattr(wiring, "session_factory", lambda: web.S)
    monkeypatch.setattr(wiring, "file_teams", lambda: TEAM)
    monkeypatch.setattr(wiring, "pbx", lambda: pbx)
    monkeypatch.setattr(jobs, "redis_client", lambda: redis)
    monkeypatch.setattr(jobs.fetch_recordings, "delay", lambda: None)
    return getattr(jobs, name)(*args), json.loads(redis.get(roster.LIVE_KEY) or "null")


def test_worker_jobs(web, monkeypatch):
    web.c.post("/api/admin/team", json=BODY)
    pbx = ts.FakePbx(_day_rows())
    out, live = run_job(monkeypatch, web, "load_team_day", riyadh_today().isoformat(), pbx=pbx)
    assert out["calls"] == 1 and live == {"604": "customer_service"}

    def add_605():                                       # added while the phone system answers the refresh
        with web.S() as s:
            s.add(TeamExtension(ext="605", team="after_sales", joined=riyadh_today()))
            s.commit()
        return [{"ext": "605", "name": "O"}, {"ext": "604", "name": "N"}]
    pbx.list_extensions = add_605
    run_job(monkeypatch, web, "sync_agents", pbx=pbx)
    with web.S() as s:
        assert s.get(Agent, "605").in_team and s.get(Agent, "604").in_team
    n, _ = run_job(monkeypatch, web, "undo_team_ext", "604", riyadh_today().isoformat())
    assert n == 0                                        # still (again) in the team: nothing is taken away


def test_the_page_sends_tasks_the_worker_knows(monkeypatch):
    from callsight import app as wiring, jobs
    from callsight.api.main import _team_job
    sent, redis = [], FakeRedis()
    monkeypatch.setattr(wiring, "redis_client", lambda: redis)
    monkeypatch.setattr(jobs.celery, "send_task", lambda name, args=(), **kw: sent.append((name, list(args), kw["queue"])))
    day = date(2026, 12, 23)
    assert _team_job("load", day, False) and _team_job("load", day, True) and not _team_job("load", day, True)
    assert _team_job("sync", None, True) and not _team_job("sync", None, True)
    assert _team_job("undo", day, False, "604")
    assert all(name in jobs.celery.tasks and q == "ingest" for name, _, q in sent) and len(sent) == 4
    assert sent[-1][1] == ["604", "2026-12-23"] and sent[0][1] == ["2026-12-23"]


def test_only_todays_calls_of_a_new_extension_are_loaded_and_undo_lets_them_go(web, monkeypatch):
    web.c.post("/api/admin/team", json=BODY)
    team, pbx = roster.merge_teams(TEAM, roster.rows()), ts.FakePbx(_day_rows())
    with web.S() as s:
        service.set_cursor(s, [{"id": 900100}])                       # the ingest already passed them
        s.commit()
        service.run_load_day(s, pbx, team, riyadh_today())
        assert service.get_cursor(s) == 900100
        service.run_ingest(s, pbx, team)                              # re-reads the last 300 rows
        got = set(s.scalars(select(Call.uid).where(Call.uid.in_(("Y604", "T604", "Y119")))))
        assert got == {"T604", "Y119"}
        c = s.scalars(select(Call).where(Call.uid == "T604")).one()
        assert (c.team, c.agent_ext, c.recording_status) == ("customer_service", "604", "pending")
        kept = {x.id: x.team for x in s.scalars(select(Call).where(Call.uid != "T604"))}
    assert web.c.delete("/api/admin/team/604").status_code == 200
    assert web.jobs[-1] == ("undo", riyadh_today(), False)
    with web.S() as s:
        q = s.scalars(select(Call).where(Call.uid == "Y119")).one()
        q.team, q.start_time = "after_sales", datetime.now(RIYADH)       # as if 604 had answered the team's call
        leg = s.scalars(select(CallLeg).where(CallLeg.uid == "Y119")).one()
        leg.from_number = "604"
        kept[q.id] = "customer_service"
        s.commit()
        run_job(monkeypatch, web, "undo_team_ext", "604", riyadh_today().isoformat())
        s.expire_all()
        c = s.scalars(select(Call).where(Call.uid == "T604")).one()
        assert (c.team, c.recording_status) == (None, "none")
        assert {x.id: x.team for x in s.scalars(select(Call).where(Call.uid != "T604"))} == kept
    web.c.post("/api/admin/team", json=BODY)                          # added again: the call is back
    with web.S() as s:
        service.run_load_day(s, pbx, roster.merge_teams(TEAM, roster.rows()), riyadh_today())
        c = s.scalars(select(Call).where(Call.uid == "T604")).one()
        assert (c.team, c.recording_status) == ("customer_service", "pending")


def test_buttons_say_when_they_must_wait_or_the_queue_is_down(web, tmp_path):
    web.c.post("/api/admin/team", json=BODY)

    def app(job):
        c = TestClient(create_app(web.S, ApiConfig(secret=SECRET, audio_dir=tmp_path, teams=lambda: TEAM, team_job=job)))
        login(c, "root")
        return c

    def down(*a):
        raise ConnectionError
    assert app(lambda *a: False).post("/api/admin/team/refresh").status_code == 429
    c = app(down)
    assert c.post("/api/admin/team/604/load").status_code == 503
    assert c.post("/api/admin/team", json={**BODY, "ext": "605"}).json() == {"ext": "605", "loading": False}   # saved


def test_command_line_follows_the_same_login_rule(web):
    with web.S() as s:
        assert auth.agent_ext_holder(s, "agent", "114", "x") == "boss"
        assert auth.agent_ext_holder(s, "agent", "114", "boss") is None
        assert auth.agent_ext_holder(s, "supervisor", "119", "x") is None


def test_waiting_readers_use_one_read(monkeypatch):
    reads = []

    def slow():
        reads.append(1)
        time.sleep(0.1)
        return ()
    monkeypatch.setattr(roster, "source", slow)
    with ThreadPoolExecutor(20) as ex:
        list(ex.map(lambda _: roster.rows(), range(20)))
    assert len(reads) == 1


@pytest.mark.shifts
def test_a_kpi_report_reads_the_table_once(web, monkeypatch):
    reads, src = [], roster.source
    web.c.post("/api/admin/team", json=BODY)
    monkeypatch.setattr(roster, "source", lambda: reads.append(1) or src())
    roster.clear()
    with web.S() as s:
        r = kpi.report(s, kpi.period_for("week", riyadh_today()), roster.merge_teams(TEAM, roster.rows()),
                       with_agent_score=True)
    assert "604" in [a["ext"] for a in r["agents"]] and len(reads) == 1


def test_after_sales_needs_no_hours(web):
    assert web.c.post("/api/admin/team", json={"ext": "605", "team": "after_sales"}).status_code == 200
    assert web.c.put("/api/admin/team/605/hours", json=HOURS).status_code == 422


# ---------- merging ----------

@pytest.mark.shifts
def test_empty_table_changes_nothing_and_file_wins():
    base = load_teams(ROOT / "config" / "teams.yaml")
    assert roster.merge_teams(base, ()) is base and shifts.rules() is shifts.file_rules()
    row = roster.Row("119", "after_sales", date(2027, 1, 1), HOURS)
    assert roster.merge_teams(base, [row]).ext_team["119"] == "customer_service"
    assert roster.merge_rules(shifts.file_rules(), [row]) == shifts.file_rules()


@pytest.mark.shifts
def test_rules_of_an_added_extension_with_one_read(monkeypatch):
    reads = []
    row = roster.Row("604", "customer_service", date(2026, 12, 23), HOURS)
    monkeypatch.setattr(roster, "source", lambda: reads.append(1) or (row,))

    def t(d, hh):
        return datetime(2026, 12, d, hh, tzinfo=RIYADH)
    assert not shifts.missed_counts("604", t(22, 14)) and shifts.missed_counts("604", t(23, 14))
    assert not shifts.missed_counts("604", t(23, 10)) and not shifts.missed_counts("604", t(26, 14))   # hours, Saturday
    assert shifts.form_due("604", t(23, 14)) == datetime(2026, 12, 23, 22, 30, tzinfo=RIYADH)
    assert not fu.is_needed(Call(direction="inbound", status="answered", agent_ext="604", talk_seconds=100,
                                 start_time=t(22, 14)), ["604"], t(1, 0))
    assert fu.is_needed(Call(direction="inbound", status="answered", agent_ext="604", talk_seconds=100,
                             start_time=t(23, 14)), ["604"], t(1, 0))
    assert len(reads) == 1


@pytest.mark.shifts
def test_kpi_uses_the_added_hours(web, monkeypatch):
    row = roster.Row("604", "customer_service", date(2026, 12, 1), {**HOURS, "days_off": []})
    monkeypatch.setattr(roster, "source", lambda: (row,))
    roster.clear()
    d = date(2026, 12, 2)
    with web.S() as s:
        for i, hh in enumerate((14, 10)):                  # lost in the queue: inside his hours / before them
            st = datetime(2026, 12, 2, hh, tzinfo=RIYADH)
            s.add(Call(uid=f"Q{i}", direction="inbound", entry="queue", customer_number=f"050000001{i}",
                       team="customer_service", start_time=st, end_time=st + timedelta(seconds=60), wait_seconds=60,
                       talk_seconds=0, total_seconds=60, status="abandoned_queue", recording_status="none"))
        s.flush()
        got = agent_score.compute(s, d, d + timedelta(days=1), ["604"], ["604"],
                                  now=datetime(2026, 12, 5, 12, tzinfo=RIYADH))
        s.rollback()
    assert got["agents"]["604"]["missed"] == 1


def test_a_read_that_started_before_clear_is_not_kept(monkeypatch):
    old, new = (), (roster.Row("604", "customer_service", date(2026, 12, 23)),)

    def slow():
        roster.clear()              # an add is committed while this read runs
        return old
    monkeypatch.setattr(roster, "source", slow)
    assert roster.rows() == old
    monkeypatch.setattr(roster, "source", lambda: new)
    assert roster.rows() == new


def test_database_error_is_raised(monkeypatch):
    def down():
        raise RuntimeError("db down")
    monkeypatch.setattr(roster, "source", down)
    with pytest.raises(RuntimeError):
        roster.rows()


# ---------- worker ----------

def test_refresh_reads_the_team_after_the_phone_system(web):
    seen = {"added": False}

    class Pbx(ts.FakePbx):
        def list_extensions(self):
            seen["added"] = True                       # the admin adds 604 while the PBX is answering
            return [{"ext": "604", "name": "New"}]

        def list_queues(self):
            return []

    def team():
        return TeamConfig(ext_team={"604": "customer_service"} if seen["added"] else {"119": "customer_service"})
    with web.S() as s:
        service.sync_agents(s, Pbx([]), team)
        assert s.get(Agent, "604").in_team


# ---------- live board ----------

BASE = TeamConfig(ext_team={"104": "customer_service"}, queue_team={"6401": "customer_service"})


@pytest.mark.parametrize("raw", [None, "x", "[]", '{"604": "sales"}', '{"6401": "customer_service"}',
                                 '{"*": "customer_service"}', '{"604": null}', '{"604": ["customer_service"]}'])
def test_live_refuses_a_bad_list(raw):
    assert roster.parse_live(raw, BASE) is None


def test_live_shows_a_running_call_after_the_add_and_keeps_the_last_list():
    redis = FakeRedis()
    svc, *_ = lb.make_service([], redis=redis, team=BASE)
    ring = CallState("c", (Member("extension", "x", "RING", ext="604"),))
    assert svc.state.apply(ring, now=1.0) == [] and svc.state.snapshot() == []
    roster.publish(redis, [roster.Row("604", "customer_service", date(2026, 12, 23))])
    deltas = asyncio.run(svc._reload_team())
    assert [d["op"] for d in deltas] == ["upsert"] and svc.state.snapshot()[0]["ringing"] == ["604"]
    redis.set(roster.LIVE_KEY, "broken")
    assert asyncio.run(svc._reload_team()) == [] and "604" in svc.state.team.ext_team
    redis.delete(roster.LIVE_KEY)
    asyncio.run(svc._reload_team())
    assert "604" in svc.state.team.ext_team
    roster.publish(redis, [])                              # undone
    asyncio.run(svc._reload_team())
    assert svc.state.team == BASE

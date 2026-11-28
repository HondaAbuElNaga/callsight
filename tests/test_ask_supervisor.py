"""Ask the supervisor (user 2026-11-28): the call's agent asks the supervisor on ext 114 how to fill the ticket. It is a
chat (call_share.kind 'ask') only that supervisor sees; no 24 h KPI; the supervisor answers, closes, can share."""
from callsight.api import auth
from callsight.db.models import AdminLog, CallShare
from sqlalchemy import select
from test_agent_supervisor_api import env, login  # noqa: F401  (env is a fixture)
from test_api import PASSWORD, engine  # noqa: F401


def _ask(client, ids, text="العميل يريد تغيير الفرع، كيف أعبئ النموذج؟"):
    return client.post(f"/api/calls/{ids['own']}/ask", json={"text": text})


def test_agent_asks_and_114_answers(env):  # noqa: F811
    client, Session, ids, *_ = env
    login(client, "ali")
    r = _ask(client, ids)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["kind"] == "ask" and d["from"] == "boss" and d["reply_state"] == "ask_waiting"
    assert d["messages"][0]["mine"] and d["messages"][0]["agent"]
    assert client.get("/api/chats").json()["unread"] == 0          # the agent's own question is read
    assert _ask(client, ids).status_code == 409                    # one open question per call
    login(client, "boss")
    lst = client.get("/api/chats").json()
    assert lst["unread"] == 1 and lst["items"][0]["id"] == d["id"]   # pops up for 114
    assert client.get(f"/api/calls/{ids['own']}").status_code == 200   # sees the whole call
    r = client.post(f"/api/chats/{d['id']}/messages", json={"text": "اختر غير محلولة وحوّلها لمشرف الفرع"})
    assert r.json()["reply_state"] == "ask_answered"
    login(client, "ali")
    assert client.get("/api/chats").json()["unread"] == 1          # the answer pops up for the agent
    login(client, "boss")
    assert client.post(f"/api/chats/{d['id']}/close").status_code == 200
    login(client, "ali")
    assert client.get("/api/chats").json()["open"] == 0
    assert _ask(client, ids, "سؤال آخر عن نفس المكالمة").status_code == 200    # closed: may ask again
    with Session() as s:
        assert s.scalars(select(AdminLog.action).where(AdminLog.action == "ask_supervisor")).all() == ["ask_supervisor"] * 2


def test_only_the_asked_supervisor_sees_it(env):  # noqa: F811
    client, Session, ids, *_ = env
    with Session() as s:
        auth.create_user(s, "boss2", PASSWORD, "supervisor", "120")
    login(client, "ali")
    sid = _ask(client, ids).json()["id"]
    for u in ("boss2", "root"):
        login(client, u)
        assert client.get("/api/chats").json()["items"] == []
        assert client.get(f"/api/chats/{sid}").status_code == 404
        assert client.post(f"/api/chats/{sid}/close").status_code == 404
        assert client.delete(f"/api/shares/{sid}").status_code == 404
        assert client.get(f"/api/calls/{ids['own']}/shares").json()["items"] == []
    login(client, "boss")
    assert [i["id"] for i in client.get(f"/api/calls/{ids['own']}/shares").json()["items"]] == [sid]


def test_who_may_ask(env):  # noqa: F811
    client, Session, ids, *_ = env
    login(client, "boss")
    assert _ask(client, ids).status_code == 403                    # staff don't ask themselves
    login(client, "sara")
    assert _ask(client, ids).status_code == 404                    # not her call
    login(client, "ali")
    assert client.post(f"/api/calls/{ids['own']}/ask", json={"text": "   "}).status_code == 422
    with Session() as s:
        s.execute(CallShare.__table__.delete())
        from callsight.db.models import AppUser
        s.query(AppUser).filter(AppUser.username == "boss").update({"active": False})
        s.commit()
    r = _ask(client, ids)
    assert r.status_code == 409 and "114" in r.json()["detail"]


def test_no_kpi_for_questions(env):  # noqa: F811
    client, Session, ids, *_ = env
    login(client, "ali")
    sid = _ask(client, ids).json()["id"]
    assert client.post(f"/api/chats/{sid}/messages", json={"text": "وأيضاً العميل يريد استرجاع المبلغ"}).status_code == 200
    with Session() as s:
        assert s.get(CallShare, sid).first_reply_at is None
    login(client, "boss")
    k = client.get("/api/kpi").json()
    assert k["shares"]["summary"]["due"] == 0


def test_asking_opens_no_recording(env):  # noqa: F811
    client, _, ids, *_ = env
    login(client, "ali")
    before = client.get(f"/api/calls/{ids['own']}/recording").status_code
    assert before != 200 and client.get(f"/api/calls/{ids['own']}").json()["has_recording"] is False
    assert _ask(client, ids).status_code == 200
    assert client.get(f"/api/calls/{ids['own']}/recording").status_code == before
    assert client.get(f"/api/calls/{ids['own']}").json()["has_recording"] is False


def test_state_archive_and_reopen(env):  # noqa: F811
    client, _, ids, *_ = env
    login(client, "ali")
    a = _ask(client, ids).json()["id"]
    login(client, "boss")
    client.post(f"/api/chats/{a}/messages", json={"text": "اختر غير محلولة"})
    login(client, "ali")
    assert client.post(f"/api/chats/{a}/messages", json={"text": "ثم ماذا؟"}).json()["reply_state"] == "ask_waiting"
    login(client, "boss")
    assert client.post(f"/api/chats/{a}/archive").status_code == 200
    login(client, "ali")
    assert client.get("/api/chats").json()["open"] == 0
    b = _ask(client, ids, "سؤال جديد").json()["id"]                 # archived: may ask again
    login(client, "boss")
    assert client.post(f"/api/chats/{a}/reopen").status_code == 409  # a newer one is open
    assert client.post(f"/api/chats/{a}/messages", json={"text": "x"}).status_code == 409
    assert client.post(f"/api/chats/{b}/close").status_code == 200
    assert client.post(f"/api/chats/{a}/reopen").status_code == 200


def test_new_114_account_takes_over(env):  # noqa: F811
    client, Session, ids, *_ = env
    login(client, "ali")
    sid = _ask(client, ids).json()["id"]
    from callsight.db.models import AppUser
    with Session() as s:
        s.query(AppUser).filter(AppUser.username == "boss").update({"active": False, "ext": None})
        s.commit()
        auth.create_user(s, "boss_new", PASSWORD, "supervisor", "114")
    login(client, "boss_new")
    assert [i["id"] for i in client.get("/api/chats").json()["items"]] == [sid]
    assert client.post(f"/api/chats/{sid}/messages", json={"text": "أنا المشرف الجديد"}).status_code == 200


def test_open_questions_cap(env):  # noqa: F811
    client, Session, ids, *_ = env
    from callsight.api import work
    login(client, "ali")
    sh = client.post(f"/api/calls/{ids['own']}/ask", json={"text": "سؤال"}).json()
    with Session() as s:               # ASK_OPEN_MAX open questions on other calls, this call's one closed
        for _ in range(work.ASK_OPEN_MAX):
            s.add(CallShare(call_id=ids["other"], from_user_id=sh["to_user_id"], to_user_id=sh["to_user_id"],
                            note="x", status="open", kind="ask"))
        s.execute(CallShare.__table__.update().where(CallShare.id == sh["id"]).values(status="closed"))
        s.commit()
    r = _ask(client, ids)
    assert r.status_code == 429, r.text

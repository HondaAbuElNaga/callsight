"""Team extensions on the admin page (spec 2026-12-23-team-editor): list, add, change hours, undo a wrong add.

Admin only and by a person (an API key is refused, even acting as an admin): an added extension's calls are saved,
transcribed and shown to supervisors. Refusals are Arabic text: the page shows them as they are.
No `from __future__ import annotations`: the route signatures use Annotated types passed in at runtime.
"""
import logging
import re
from datetime import date, datetime

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import roster, shifts
from ..agent_score import TEAM as HOURS_TEAM          # customer_service: the only team whose KPI % uses work hours
from ..config import RIYADH
from ..db.models import (Agent, AppUser, Call, CallFollowup, CallFollowupNote, ForwardPerson, JobRun, Queue,
                         TeamExtension)
from ..ingest.classify import TeamConfig
from ..ingest.service import let_go

log_ = logging.getLogger(__name__)
EXT = re.compile(r"[0-9]{1,6}")
HHMM = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
TIMES = ("start", "day_end", "missed_until", "form_due")


class HoursIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: str = ""
    day_end: str = ""
    missed_until: str = ""
    form_due: str = ""
    days_off: list[str] = []


class TeamIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ext: str
    team: str
    hours: HoursIn | None = None


def today() -> date:
    return datetime.now(RIYADH).date()


def base_teams(cfg) -> TeamConfig:
    return (cfg.file_teams or cfg.teams)()


def team_now(s: Session, cfg) -> TeamConfig:
    """The team list as this transaction sees it (the shared copy may be 30 s old)."""
    return roster.merge_teams(base_teams(cfg), roster.read(s))


def check_hours(h: HoursIn | None) -> dict:
    """-> the shifts.yaml form of one employee's hours, or 422."""
    if h is None or not all(HHMM.fullmatch(getattr(h, k)) for k in TIMES):
        raise HTTPException(422, "اكتب مواعيد العمل الأربعة كاملة (مثل 13:00)")
    if any(d not in shifts.WEEKDAYS for d in h.days_off):
        raise HTTPException(422, "يوم راحة غير معروف")
    if h.day_end <= h.start:
        raise HTTPException(422, f"«آخر وقت لمكالمات اليوم» ({h.day_end}) يجب أن يكون بعد «بداية العمل» ({h.start})")
    if h.missed_until < h.day_end:
        raise HTTPException(422, f"«آخر وقت لاحتساب الفائتة» ({h.missed_until}) لا يمكن أن يكون قبل "
                                 f"«آخر وقت لمكالمات اليوم» ({h.day_end})")
    if h.form_due < h.day_end:
        raise HTTPException(422, f"«آخر موعد للنماذج» ({h.form_due}) لا يمكن أن يكون قبل "
                                 f"«آخر وقت لمكالمات اليوم» ({h.day_end})")
    off = [d for d in shifts.WEEKDAYS if d in h.days_off]
    if len(set(off) | {shifts.WEEKDAYS[i] for i in shifts.file_rules().holidays}) >= 7:
        raise HTTPException(422, "يجب أن يبقى يوم عمل واحد على الأقل في الأسبوع")
    return {**{k: getattr(h, k) for k in TIMES}, "days_off": off}


def hours_text(h: dict | None) -> str:
    if not h:
        return "-"
    return f"{h['start']}-{h['day_end']}/{h['missed_until']}/{h['form_due']} off:{','.join(d[:3] for d in h['days_off']) or '-'}"


def shift_dict(sh: shifts.Shift | None) -> dict | None:
    if sh is None:
        return None
    return {**{k: f"{getattr(sh, k):%H:%M}" for k in TIMES},
            "days_off": [shifts.WEEKDAYS[i] for i in sorted(sh.days_off)]}


def register(app: FastAPI, *, DB, Admin, cfg, log, by_hand) -> None:

    def send(kind: str, day: date | None = None, again: bool = False, ext: str | None = None) -> bool | None:
        """None = the worker queue cannot be reached (the saved change stays; the nightly check loads the calls)."""
        if cfg.team_job is None:
            return None
        try:
            return cfg.team_job(kind, day, again, ext)
        except Exception as exc:  # noqa: BLE001
            log_.warning("team job %s not sent (%s)", kind, type(exc).__name__)
            return None

    def queued(kind: str, day: date | None = None) -> dict:
        got = send(kind, day, again=True)
        if got is None:
            raise HTTPException(503, "تعذر إرسال الطلب إلى الخادم. أعد المحاولة بعد قليل.")
        if not got:
            raise HTTPException(429, "طُلب ذلك قبل أقل من دقيقتين. انتظر قليلًا.")
        return {"ok": True}

    def page_row(s: Session, ext: str) -> TeamExtension:
        r = s.get(TeamExtension, ext)
        if r is None or ext in base_teams(cfg).ext_team:
            raise HTTPException(404, f"التحويلة {ext} ليست مضافة من هذه الصفحة")
        return r

    def free_phones(s: Session, taken: TeamConfig) -> list[Agent]:
        """Phone-system extensions that may join a team."""
        bad = (set(taken.ext_team) | set(taken.queue_team) | set(s.scalars(select(Queue.number)))
               | set(s.scalars(select(ForwardPerson.ext).where(ForwardPerson.ext.is_not(None))))
               | set(s.scalars(select(AppUser.ext).where(AppUser.ext.is_not(None), AppUser.role != "agent"))))
        return [a for a in s.scalars(select(Agent)) if a.ext not in bad and EXT.fullmatch(a.ext)]

    @app.get("/api/admin/team")
    def team_list(user: Admin, s: DB) -> dict:
        base, extra = base_teams(cfg), {r.ext: r for r in roster.read(s)}
        now, fr = roster.merge_teams(base, extra.values()), shifts.file_rules()
        used = roster.merge_rules(fr, extra.values())
        names = dict(s.execute(select(Agent.ext, Agent.name)).all())
        jobs = {j.job: j for j in s.scalars(select(JobRun).where(JobRun.job.in_(("sync_agents", "load_team_day"))))}

        def ok_at(job: str) -> str | None:
            return jobs[job].last_ok_at.isoformat() if job in jobs and jobs[job].last_ok_at else None

        out = []
        for ext, team in sorted(now.ext_team.items(), key=lambda x: (len(x[0]), x[0])):
            page = ext not in base.ext_team
            joined = extra[ext].joined if page else fr.joined.get(ext)
            hours = shift_dict(used.shifts.get(ext))         # what KPI and forms really use
            since = max((d for d in (joined, fr.since) if d), default=None)
            out.append({"ext": ext, "name": names.get(ext) or "", "team": team, "page": page,
                        "joined": joined.isoformat() if joined else None,
                        "hours": hours,
                        "changed": not page and hours != shift_dict(fr.shifts.get(ext)),        # hours changed here, not the ones of the file
                        "hours_since": since.isoformat() if since else None,      # new hours re-judge days from here
                        "can_edit": team == HOURS_TEAM,
                        "today": page and joined == today()})
        phones = sorted(free_phones(s, now), key=lambda a: (len(a.ext), a.ext))
        return {"rows": out, "phones": [{"ext": a.ext, "name": a.name or ""} for a in phones],
                "teams": sorted(set(base.ext_team.values())), "hours_team": HOURS_TEAM,
                "synced_at": ok_at("sync_agents"), "loaded_at": ok_at("load_team_day")}

    @app.post("/api/admin/team")
    def add(body: TeamIn, request: Request, user: Admin, s: DB) -> dict:
        by_hand(request)
        ext = body.ext.strip()
        if not EXT.fullmatch(ext):
            raise HTTPException(422, "التحويلة أرقام فقط")
        roster.lock(s)
        base, now = base_teams(cfg), team_now(s, cfg)
        if body.team not in base.ext_team.values():
            raise HTTPException(422, "فريق غير معروف")
        if ext in now.ext_team:
            raise HTTPException(409, f"التحويلة {ext} موجودة في الفريق من قبل")
        if ext in now.queue_team or s.get(Queue, ext) is not None:
            raise HTTPException(422, f"الرقم {ext} طابور انتظار وليس تحويلة موظف")
        if s.scalar(select(ForwardPerson.id).where(ForwardPerson.ext == ext).limit(1)) is not None:
            raise HTTPException(409, f"التحويلة {ext} تخص مشرف فرع تُحوَّل إليه المشكلات")
        agent = s.get(Agent, ext)
        if agent is None:
            raise HTTPException(422, f"التحويلة {ext} غير موجودة في السنترال. حدّث القائمة ثم أعد المحاولة.")
        staff = s.scalars(select(AppUser).where(AppUser.ext == ext, AppUser.role != "agent")).first()
        if staff is not None:
            raise HTTPException(409, f"التحويلة {ext} مسجلة على حساب {staff.username}. غيّر تحويلته أولًا"
                                     + (" (حساب المدير من سطر الأوامر)." if staff.role == "admin" else "."))
        hours = check_hours(body.hours) if body.team == HOURS_TEAM else None
        day, was = today(), ""
        if (left := s.get(TeamExtension, ext)) is not None:      # old hours of an extension since taken out of the file
            was = f"{hours_text(left.hours)} -> "
            s.delete(left)
            s.flush()
        s.add(TeamExtension(ext=ext, team=body.team, joined=day, hours=hours, added_by=user.id))
        agent.team, agent.in_team = body.team, True
        log(s, user, "team_add", f"{ext} {body.team} {day.isoformat()}", was + (hours_text(hours) or "-") if was else hours_text(hours))
        s.commit()
        roster.clear()
        return {"ext": ext, "loading": bool(send("load", day))}

    @app.put("/api/admin/team/{ext}/hours")
    def change_hours(ext: str, body: HoursIn, request: Request, user: Admin, s: DB) -> dict:
        by_hand(request)
        roster.lock(s)
        team = team_now(s, cfg).ext_team.get(ext)
        if team is None:
            raise HTTPException(404, f"التحويلة {ext} ليست من تحويلات الفريق")
        if team != HOURS_TEAM:
            raise HTTPException(422, "مواعيد العمل لفريق خدمة العملاء فقط")
        new, r = check_hours(body), s.get(TeamExtension, ext)
        fr = shifts.file_rules()
        in_file = shift_dict(fr.shifts.get(ext)) if ext in base_teams(cfg).ext_team else None
        old = shift_dict(roster.merge_rules(fr, roster.read(s)).shifts.get(ext))      # what is used until now
        if new != old:
            log(s, user, "team_hours", ext, f"{hours_text(old)} -> {hours_text(new)}")
            if new == in_file and r is not None:
                s.delete(r)                          # back to the file's hours: nothing to keep here
            elif r is None:
                s.add(TeamExtension(ext=ext, hours=new, added_by=user.id))
            else:
                if r.team and (ext in fr.shifts or ext in fr.joined):   # added here, later copied into the files
                    r.team = r.joined = None                            # so the files win: now only an hours row
                r.hours = new
            s.commit()
            roster.clear()
        return {"ext": ext, "hours": new}

    @app.delete("/api/admin/team/{ext}")
    def undo(ext: str, request: Request, user: Admin, s: DB) -> dict:
        by_hand(request)
        roster.lock(s)
        r = page_row(s, ext)
        if r.joined != today():
            raise HTTPException(409, "يمكن التراجع في يوم الإضافة فقط. لإيقاف موظف أوقف حسابه من «المستخدمون».")
        login = s.scalars(select(AppUser).where(AppUser.ext == ext)).first()
        if login is not None:
            raise HTTPException(409, f"التحويلة {ext} مستخدمة في حساب {login.username}. أوقف الحساب واحذف تحويلته أولًا.")
        worked = s.scalar(select(Call.id).outerjoin(CallFollowup, CallFollowup.call_id == Call.id)
                          .outerjoin(CallFollowupNote, CallFollowupNote.call_id == Call.id)
                          .where(or_(CallFollowup.owner_ext == ext,
                                     (Call.agent_ext == ext) & CallFollowupNote.id.is_not(None))).limit(1))
        if worked is not None:
            raise HTTPException(409, f"توجد نماذج متابعة محفوظة على مكالمات التحويلة {ext}")
        agent = s.get(Agent, ext)
        if agent is not None:
            agent.team, agent.in_team = None, False
        day = r.joined
        log(s, user, "team_undo", f"{ext} {r.team}")
        s.delete(r)
        s.commit()
        roster.clear()
        # its calls leave the team on the worker, after a load that may still be running; no queue: here, now
        if not send("undo", day, ext=ext):
            let_go(s, ext, day, team_now(s, cfg))
            s.commit()
        return {"ok": True}

    @app.post("/api/admin/team/refresh")
    def refresh(request: Request, user: Admin) -> dict:
        by_hand(request)
        return queued("sync")

    @app.post("/api/admin/team/{ext}/load")
    def load(ext: str, request: Request, user: Admin, s: DB) -> dict:
        by_hand(request)
        r = page_row(s, ext)
        if r.joined != today():
            raise HTTPException(409, "تحميل المكالمات متاح في يوم الإضافة فقط")
        return queued("load", r.joined)

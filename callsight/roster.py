"""Extensions the admin adds on the web page (spec 2026-12-23-team-editor, table team_extension).

config/teams.yaml + config/shifts.yaml stay the base; the table only adds to them (the file wins on a conflict).
app.teams() and shifts.rules() both merge the same in-process copy, so an extension never appears without its start
day and hours. The copy is at most CACHE_SECONDS old; the admin routes clear it after their commit. A database error
is raised, never hidden: an extension that silently disappears would make the ingest skip its calls.

The `live` service has no database: the worker writes the added extensions to the Redis key LIVE_KEY (publish), and
`live` adds them to its own YAML list (parse_live checks every value).
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, replace
from datetime import date
from typing import Callable, Iterable

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import shifts
from .ingest.classify import TeamConfig

CACHE_SECONDS = 30.0
LIVE_KEY = "team:extra"
MAX_LIVE = 200
_LOCK_ID = 20261223          # pg advisory lock: team list and login changes, one at a time
_EXT = re.compile(r"[0-9]{1,6}")


@dataclass(frozen=True)
class Row:
    ext: str
    team: str
    joined: date
    hours: dict | None = None        # shifts.yaml form: {start, day_end, missed_until, form_due, days_off}


def read(s: Session) -> tuple[Row, ...]:
    from .db.models import TeamExtension as T
    return tuple(Row(r.ext, r.team, r.joined, r.hours) for r in s.scalars(select(T).order_by(T.ext)))


def _from_db() -> tuple[Row, ...]:
    from .app import session_factory
    with session_factory()() as s:
        return read(s)


source: Callable[[], tuple[Row, ...]] = _from_db      # tests replace it (conftest: empty)
_guard = threading.Lock()
_copy: tuple[float, tuple[Row, ...]] | None = None
_generation = 0


def rows() -> tuple[Row, ...]:
    global _copy
    now = time.monotonic()
    got = _copy
    if got is not None and now - got[0] < CACHE_SECONDS:
        return got[1]
    gen = _generation
    fresh = tuple(source())
    with _guard:
        if gen == _generation:       # cleared while we were reading: that read may be old, do not keep it
            _copy = (now, fresh)
    return fresh


def clear() -> None:
    global _copy, _generation
    with _guard:
        _copy = None
        _generation += 1


# ---------- merging (pure) ----------

def merge_teams(base: TeamConfig, extra: Iterable[Row]) -> TeamConfig:
    add = {r.ext: r.team for r in extra if r.ext not in base.ext_team}
    return replace(base, ext_team={**base.ext_team, **add}) if add else base


def merge_rules(base: shifts.Rules, extra: Iterable[Row]) -> shifts.Rules:
    known = set(base.shifts) | set(base.joined)
    add = [r for r in extra if r.ext not in known]
    if not add:
        return base
    return replace(base, joined={**base.joined, **{r.ext: r.joined for r in add}},
                   shifts={**base.shifts, **{r.ext: shifts.parse_shift(r.ext, r.hours) for r in add if r.hours}})


_merged: tuple[object, object, shifts.Rules] | None = None


def merged_rules(base: shifts.Rules) -> shifts.Rules:
    """Called for every call row: merged once per copy, not once per call."""
    global _merged
    extra = rows()
    if not extra:
        return base
    m = _merged
    if m is None or m[0] is not base or m[1] is not extra:
        _merged = m = (base, extra, merge_rules(base, extra))
    return m[2]


# ---------- writers ----------

def lock(s: Session) -> None:
    """Held until the transaction ends. Take it BEFORE the checks: adding an extension, undoing it, and creating or
    changing a login must not pass each other's checks at the same time."""
    s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_ID})


# ---------- the live board (no database there) ----------

def publish(redis, extra: Iterable[Row]) -> None:
    redis.set(LIVE_KEY, json.dumps({r.ext: r.team for r in extra}))


def parse_live(raw, base: TeamConfig) -> TeamConfig | None:
    """The Redis value -> base + the added extensions; None = missing or not usable (keep the last good list).
    Only adds plain extension numbers to teams the file knows: a bad value can never open the board to other calls."""
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or len(data) > MAX_LIVE:
        return None
    known = set(base.ext_team.values())
    for ext, team in data.items():
        if not _EXT.fullmatch(ext) or not isinstance(team, str) or team not in known or ext in base.queue_team:
            return None
    return replace(base, ext_team={**data, **base.ext_team})

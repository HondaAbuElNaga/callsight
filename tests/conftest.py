"""Shared test setup."""
import pytest

from callsight import roster, shifts


@pytest.fixture(autouse=True)
def _no_shifts(request, monkeypatch):
    """Employee shifts (config/shifts.yaml) are switched off in every test except those marked `shifts`: many
    tests make calls at the real time of day, which the shifts would move to the next work day."""
    if request.node.get_closest_marker("shifts") is None:
        monkeypatch.setattr(shifts, "rules", lambda: shifts.Rules(None, frozenset(), {}))


@pytest.fixture(autouse=True)
def _no_page_extensions(monkeypatch):
    """No extensions added on the admin page (table team_extension) unless a test sets roster.source itself. Also
    keeps tests away from DATABASE_URL (the real database)."""
    monkeypatch.setattr(roster, "source", lambda: ())
    roster.clear()
    yield
    roster.clear()

# Tasks: add an employee extension from the admin page (2026-12-23)

- [x] 0. User approves the spec. -> approved 2026-12-23 on condition of a 3-agent plan review; findings written in
- [x] 1. Branch `spec/2026-12-23-team-editor` from main.
- [x] 2. Migration 0034 + model; `callsight/roster.py`; merge in `app.teams()` and `shifts.rules()`; tests.
- [x] 3. Worker: `load_today` task, publish to Redis before each fetch, `sync_agents` order; tests.
- [x] 4. `live` re-reads the list; tests.
- [x] 5. Admin routes + lock + login checks + admin log; tests.
- [x] 6. Web: panel, pickers, Arabic messages, log labels, KPI page text.
- [x] 7. Docs and the remaining "teams.yaml" texts; route list in `tests/test_agent_role.py`.
- [x] 8. Verify: full pytest + web build + browser check; tick the criteria. -> 1161 passed, 9 skipped, 1 failed (test_llm_config_from_env: local .env, known); web build OK; add / login / hours / refusal / log checked in the browser on a scratch database (undo: tests only)
- [x] 9. 3-agent code review; fix confirmed findings. -> no critical / high; confirmed medium + low fixed (see spec)
- [ ] 10. Roadmap line; user says "ok push" -> push to main (= live deploy), check the board says connected, user adds 604.

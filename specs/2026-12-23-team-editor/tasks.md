# Tasks: add an employee extension from the admin page (2026-12-23)

- [x] 0. User approves the spec. -> approved 2026-12-23 on condition of a 3-agent plan review; findings written in
- [x] 1. Branch `spec/2026-12-23-team-editor` from main.
- [ ] 2. Migration 0034 + model; `callsight/roster.py`; merge in `app.teams()` and `shifts.rules()`; tests.
- [ ] 3. Worker: `load_today` task, publish to Redis before each fetch, `sync_agents` order; tests.
- [ ] 4. `live` re-reads the list; tests.
- [ ] 5. Admin routes + lock + login checks + admin log; tests.
- [ ] 6. Web: panel, pickers, Arabic messages, log labels, KPI page text.
- [ ] 7. Docs and the remaining "teams.yaml" texts; route list in `tests/test_agent_role.py`.
- [ ] 8. Verify: full pytest + web build + browser check; tick the criteria.
- [ ] 9. 3-agent code review; fix confirmed findings.
- [ ] 10. Roadmap line; user says "ok push" -> push to main (= live deploy), check the board says connected, user adds 604.

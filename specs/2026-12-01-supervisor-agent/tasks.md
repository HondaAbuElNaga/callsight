# Tasks: 114 = supervisor and agent (2026-12-01)

- [x] 0. User approves the spec + answers the 2 open questions. → approved 2026-12-01 (shift like 119, start = go-live day)
- [x] 1. Branch `spec/2026-12-01-supervisor-agent` from main; commit spec + tasks. → done
- [x] 2. Tests first: form/note on own call, blocked on others, start day, shift, ask refused, KPI list, «متابعاتي». → tests/test_supervisor_agent.py (10 tests)
- [x] 3. Config: `teams.yaml` (114 in customer_service + `joined`), `config.py` reads `joined`, `shifts.yaml` line for 114. → `joined` in shifts.yaml instead (same loader)
- [x] 4. Start-day rule in forms, missed calls and KPI for exts in `joined`. → shifts.joined_at, needed_conditions/is_needed, missed_counts, agent_score.window
- [x] 5. Server: `mine` in the form payload; refuse ask on own call. → `mine`; forward answer on own call; ask already 403 for staff
- [x] 6. Web: form/notes/search on own calls for staff; no AskBox there; «مكالماتي» + «متابعاتي» buttons. → done
- [x] 7. Docs: `docs/permissions.md` (supervisor with team ext), roadmap. → permissions.md + docs/supervisor-as-agent.md
- [x] 8. Verify: full pytest + web build in Docker; tick acceptance criteria. → 1083 passed, 9 skipped, 1 failed (test_llm_config_from_env: fails on main too, local .env); web `tsc -b && vite build` OK in Docker
- [x] 9. 3-agent review (bugs, security, accuracy); fix confirmed findings. → 3 reviewers: 9 findings (3 medium, 6 low), all confirmed and fixed (roadmap one → task 10); full pytest 1087 passed (same 1 unrelated local-.env failure)
- [ ] 10. Roadmap line; set `joined` to the go-live day; user says "ok push" → push to main (= live deploy), restart `live`, test with the 114 login.

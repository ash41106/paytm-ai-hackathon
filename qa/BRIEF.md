# QA / Dev loop brief (shared by every agent)

## Problem statement (Paytm Build for India AI Hackathon, PS 3: "Credit: grow the book and the segments")
- **Credit that shows up at the right moment:** move from "apply for a loan" to "money is available when the need arises". Who is the user, and what is the moment?
- **Credit for the merchant and the micro-enterprise:** our merchants already show us their cash flows. What lending products would they trust and keep using?

## Project
Monorepo at `d:\Paytm hackathon`: `backend/` (FastAPI, Python venv at `backend/.venv`), `frontend/` (React+Vite+TS+Tailwind v4+recharts).
Read `HANDOVER.md` and `README.md` first. Do not break the verified demo numbers in HANDOVER section 4 unless the change is a deliberate improvement; update HANDOVER if they change.

## Isolation rules (IMPORTANT, a live demo is running)
- A demo backend runs on :8000 and the demo UI on :5173. **Never stop or restart them.** Never kill processes you did not start.
- For testing, start your own backend: `cd backend && .venv/Scripts/python -m uvicorn main:app --port 8100` (run it in the background), and stop it **by its own PID** when you finish.
  Use a separate DB so the demo audit log stays clean: set env `PULSE_DB_PATH` (supported by database.py) to e.g. `backend/test_<name>.db`, and delete it afterwards.
- UI checks: `cd frontend && API_TARGET=http://localhost:8100 UI_PORT=5180 npx vite --bypass-lock` (background; the flag is needed because the demo Vite already runs); stop it by PID afterwards.
- Do NOT run git commit or push; the coordinator does that after each round.
  Headless browser: playwright-core is installed at `C:/Users/Ashpreet Singh/AppData/Local/Temp/claude/s/196356514550/scratchpad/e2e` (run node scripts from there). Chrome: `C:/Program Files/Google/Chrome/Application/chrome.exe`.
- Shell: Git Bash on Windows. Set `PYTHONIOENCODING=utf-8` for Python output containing ₹.
- Quality gates that must stay green: `frontend: npm run build` (0 TS errors), `python smoke_test.py` (point it at your port via env `PULSE_API`), and `backend/.venv/Scripts/python -m pytest backend/tests -q`.

## Scoring rubric (tester), 100 points
| Criterion | Pts | What counts |
|---|---|---|
| Correctness | 25 | Computations are right, edge cases handled, no crashes, numbers internally consistent |
| Problem-statement fit | 25 | Directly serves "credit at the right moment" and/or "merchant credit they trust and keep using" |
| Robustness and security | 15 | Validation, failure modes, consent/RBAC respected, no PII leaks |
| UX and demo value | 20 | Clear and compelling for judges in a 3-minute demo, honest labelling, no console errors |
| Code quality and tests | 15 | Readable, typed, automated tests exist and pass |

Tester output: write `qa/<feature-slug>/score_round<N>.md` containing the score table, the total, and a **prioritised, concrete fix list** (file:line, what is wrong, expected behaviour). Be strict and independent: a 90+ means a senior fintech judge would find nothing material to criticise.
Developer output: implement the fixes, add or extend tests in `backend/tests/` (pytest + fastapi TestClient), keep all gates green, and append a short entry to `qa/<feature-slug>/dev_log.md`.

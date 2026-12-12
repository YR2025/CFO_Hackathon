# SmartLedger — Autonomous CFO Agent Runbook (v1.5)

## 1. Port Allocation
- **Backend API**: `http://127.0.0.1:8001` (Swagger `/docs` at `http://127.0.0.1:8001/docs`)
- **Frontend UI**: `http://localhost:5173` (CFO Agent at `http://localhost:5173/cfo-agent`)
- **PostgreSQL 16 (Docker)**: `127.0.0.1:5433`
- **Local Ollama (optional)**: `127.0.0.1:11434`
- **Port `8000` is strictly reserved and never used by SmartLedger.**

## 2. Local AI Configuration (`.env`)
By default, `LOCAL_AI_ENABLED=false` (server-level hard lock → `deterministic_fallback` mode with zero outbound Ollama calls).
To enable optional local Ollama inference:
```env
LOCAL_AI_ENABLED=true
LOCAL_AI_BASE_URL=http://ollama:11434   # or http://10.x.x.x:11434 for a LAN Ollama host
LOCAL_AI_MODEL=qwen2.5:1.5b
```
**Memory Note (WSL2 / 8 GB RAM hosts):**
Running PostgreSQL + Backend + Frontend + Ollama requires ~3.9 GB RAM. Either set `%USERPROFILE%\.wslconfig`:
```ini
[wsl2]
memory=4GB
```
then run `wsl --shutdown`, OR host Ollama on another LAN machine. If the host cannot run Ollama smoothly, keep `LOCAL_AI_ENABLED=false` — all numbers, evidence, Boardroom synthesis, and Scenario Lab tools remain 100% identical in `deterministic_fallback` mode.

## 3. Starting Services
### Docker Compose (with optional AI profile)
```bash
docker compose --profile ai up -d --build
docker exec -it smartledger-ollama ollama pull qwen2.5:1.5b
```
Then verify under **Settings → Local AI & Models → Test Connection**.

### Native Local Development (Python 3.13 + SQLite + Node 24)
```powershell
# Backend
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload

# Frontend
cd frontend
npm run dev
```

## 4. Database Migrations
```bash
cd backend
alembic upgrade head
alembic heads   # expected: 20261210_0004 (head)
```

## 5. Latency Check & Demo Seeding
- If local LLM inference exceeds 20s per call, set `CFO_AGENT_BOARDROOM_LLM_ROUNDS=1`.
- Demo dataset (2026, 12 months, exact Section 10/11 totals) is in `backend/sample_data/demo_cfo_agent/v13_2026/`.
- Use a fresh company per rehearsal; never manually upload the same CSV twice into the same company.
- Set TopBar period to **December 2026** for investigation runs, and **FY 2026** for full-year Dashboard review.

## 6. Verification & Benchmark Commands
```powershell
# Backend
cd backend
.\.venv\Scripts\python.exe -m pytest -q
$env:PYTHONPATH="."; .\.venv\Scripts\python.exe scripts\run_benchmark.py

# Frontend
cd frontend
node --test tests/cfo_agent_frontend.test.mjs
node --test tests/financial_ui_verification.test.mjs
node --test tests/cfo_agent_ui.test.mjs
node --test tests/cfo_agent_v14.test.mjs
npm run typecheck
npm run build
```

## 7. Pre-Demo Checklist
- `http://127.0.0.1:8001/docs` responds `200 OK`
- `GET /api/v1/cfo-agent/tools` returns **23** registered tools
- December 2026 Dashboard totals: Revenue `1,205,000.00`, Expenses `906,000.00`, Net Profit `299,000.00`
- `?demo=1` wrong-number injection is caught and logged by the pure-code Verifier

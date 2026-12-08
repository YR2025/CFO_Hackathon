# SmartLedger – Local-First & Offline Installation Guide

## 1. Architecture Overview

SmartLedger runs **100% inside company infrastructure** with zero required cloud services, zero external AI APIs, zero external file processing, and zero telemetry transmission.

| Component | Container / Runtime | Default Local Port | Persistence Volume |
| --- | --- | --- | --- |
| React Frontend | `smartledger-frontend` | `127.0.0.1:5173` | Stateless |
| FastAPI Backend | `smartledger-backend` | `127.0.0.1:8001` *(Port 8000 untouched)* | `./backend/storage` (`uploads/` + `backups/`) |
| PostgreSQL 16 | `smartledger-postgres` | `127.0.0.1:5433` *(Dev)* / Internal only *(Prod)* | `smartledger_pgdata` |
| Local AI (Ollama) | `smartledger-ollama` *(optional `--profile ai`)* | `127.0.0.1:11434` *(Dev)* / Internal only *(Prod)* | `smartledger_ollama_models` |

---

## 2. Resource Budgets & Hardware Profiles

| Environment | Hardware Spec | Compose File | Recommended Model | Expected Total RAM |
| --- | --- | --- | --- | --- |
| **Lean Dev (No AI)** | 8 GB RAM (5.9 GB usable), Ryzen 7, Windows 11 | `docker-compose.yml` | *(AI stopped)* | ~350–550 MB (PG + Backend + Frontend) |
| **Dev + CPU Local AI** | 8 GB RAM, CPU-only / 2 GB integrated GPU | `docker-compose.yml --profile ai` | `qwen2.5:1.5b` or `llama3.2:1b` | ~1.8–2.4 GB peak during inference; unloads after `2m` idle (`OLLAMA_KEEP_ALIVE=2m`) |
| **Mid-Range GPU Server** | 16 GB RAM, 6 GB VRAM GPU | `docker-compose.prod.yml` | `qwen2.5:3b` | ~3.0–4.0 GB |
| **On-Premise Server / LAN AI** | 32 GB RAM, 8–16+ GB GPU or separate LAN Ollama host | `docker-compose.prod.yml` | `qwen2.5:7b-instruct-q4_K_M` | ~6.0–7.5 GB |

---

## 3. Development Quick Start (8 GB RAM Machine)

### Standard Lean Startup (Recommended Daily Dev — AI Stopped)
```bash
cp .env.example .env
docker compose up -d --build
```
- The entire deterministic financial dashboard, Excel/CSV flexible import wizard, SQL connectors, reports, and Data Management work at full speed with zero AI RAM overhead.
- Port `8000` is never used by SmartLedger.

### Optional Startup with Local Ollama AI (`--profile ai`)
```bash
docker compose --profile ai up -d
# Provision a lightweight 1B-2B quantized instruction model ONCE:
docker exec -it smartledger-ollama ollama pull qwen2.5:1.5b
# Verify locally installed models:
docker exec -it smartledger-ollama ollama list
```
Then open **Settings → Local AI & Models**, set URL to `http://ollama:11434` (inside Docker) or `http://127.0.0.1:11434` (native host), click **Test Ollama Connection**, and enable Local AI assistance.

---

## 4. Production & Air-Gapped Offline Deployment

### Step 1: Prepare Artifacts on a Connected Staging Host
```bash
# Save Docker images
docker compose -f docker-compose.prod.yml build
docker save postgres:16-alpine ollama/ollama:latest smartledger-backend smartledger-frontend -o smartledger_images.tar

# Pull model once and archive the Ollama models directory
ollama pull qwen2.5:3b
tar -czf smartledger_ollama_models.tar.gz -C ~/.ollama models
```

### Step 2: Transfer & Load on Air-Gapped Company Server
```bash
docker load -i smartledger_images.tar
docker volume create smartledger_prod_ollama_models
docker run --rm -v smartledger_prod_ollama_models:/root/.ollama -v $(pwd):/in alpine \
  tar -xzf /in/smartledger_ollama_models.tar.gz -C /root/.ollama
```

### Alternative: Offline GGUF Modelfile Import
If distributing a standalone quantized `.gguf` file offline:
```dockerfile
# Modelfile
FROM ./qwen2.5-1.5b-instruct-q4_k_m.gguf
PARAMETER temperature 0
PARAMETER num_ctx 2048
```
```bash
docker cp ./qwen2.5-1.5b-instruct-q4_k_m.gguf smartledger-prod-ollama:/tmp/
docker cp ./Modelfile smartledger-prod-ollama:/tmp/
docker exec smartledger-prod-ollama ollama create smartledger-prep -f /tmp/Modelfile
```

### Step 3: Start Offline in Strict Local Mode
Configure `.env` with strong secrets (`POSTGRES_PASSWORD`, `JWT_SECRET_KEY`, `ENCRYPTION_KEY`) and:
```env
SMARTLEDGER_DEPLOYMENT_MODE=local
LOCAL_AI_ENABLED=true
LOCAL_AI_REQUIRED_ON_STARTUP=true
LOCAL_AI_BASE_URL=http://ollama:11434
LOCAL_AI_MODEL=qwen2.5:3b
```
Start the stack:
```bash
docker compose -f docker-compose.prod.yml up -d
```
With `SMARTLEDGER_DEPLOYMENT_MODE=local` and `LOCAL_AI_REQUIRED_ON_STARTUP=true`, backend startup **fails fast and clearly** if Ollama is unreachable or the configured model is missing—never silently falling back to any external cloud API.

---

## 5. Moving to a Dedicated LAN AI Server Later (No Code Changes)
To offload inference to a separate GPU machine on the company LAN (e.g., `10.0.10.20`):
1. Run Ollama on `10.0.10.20:11434` firewalled to allow traffic **only** from the SmartLedger backend host IP.
2. Update `.env` (or Settings → Local AI & Models):
   ```env
   LOCAL_AI_BASE_URL=http://10.0.10.20:11434
   LOCAL_AI_MODEL=qwen2.5:7b-instruct-q4_K_M
   LOCAL_AI_MAX_CONCURRENCY=2
   LOCAL_AI_NUM_CTX=4096
   ```
3. Restart backend — zero application code modifications required.

---

## 6. Required Network Ports & Firewall Rules

| Port | Protocol | Exposure Policy | Purpose |
| --- | --- | --- | --- |
| `5173` (or `443` via internal reverse proxy) | TCP | Localhost or Private Company LAN only | SmartLedger Web UI |
| `8001` | TCP | Localhost or Private Company LAN only | SmartLedger FastAPI Backend |
| `5433` (Dev) / `5432` (Prod internal) | TCP | **NEVER public** (`127.0.0.1` in dev, internal Docker bridge only in prod) | PostgreSQL 16 Database |
| `11434` | TCP | **NEVER public** (`127.0.0.1` in dev, internal Docker bridge only in prod) | Local Ollama Runtime |
| Outbound Internet (`80`/`443`) | TCP | **Blocked (Deny All)** during normal operation | Zero outbound telemetry, zero cloud AI, zero runtime model downloads |

# SmartLedger – Local-First Security & Data Privacy Architecture

## 1. Zero-Cloud & Data Sovereignty Guarantees

SmartLedger is engineered so financial ledgers, uploaded Excel/CSV files, bank statements, budgets, and chart of accounts **never leave the company's local infrastructure**.

1. **Zero Cloud AI Dependencies:** `backend/requirements.txt` contains zero cloud AI SDKs (no `openai`, `anthropic`, `google-generativeai`, `cohere`, `mistralai`, `boto3`, or hosted telemetry packages). This is continuously asserted by automated test `test_privacy_blocks_all_cloud_ai_urls_and_no_cloud_sdks_in_requirements`.
2. **Strict Local-Only URL Enforcement (`privacy.py`):** Every Local AI configuration update, health check, startup check, and inference request passes through `validate_local_ai_url()`. Known cloud AI domains (`api.openai.com`, `api.anthropic.com`, `generativelanguage.googleapis.com`, `openrouter.ai`, etc.) and public internet hosts/IPs are **hard-blocked** with `LocalPrivacyViolationError` (HTTP `400`). Only loopback (`127.0.0.1`/`localhost`), Docker internal service hostnames (`ollama`), and RFC-1918 private LAN IPs (`10.x`, `172.16-31.x`, `192.168.x`) are permitted.
3. **Zero Silent Cloud Fallback:** When `SMARTLEDGER_DEPLOYMENT_MODE=local`, an unavailable AI runtime either fails startup fast (when `LOCAL_AI_REQUIRED_ON_STARTUP=true`) or degrades cleanly to deterministic rule-based mapping (when optional)—it never contacts an external provider.
4. **Minimal Data Minimization for Local LLM:** Complete uploaded spreadsheets are **never** transmitted to the local LLM. Only column headers, inferred types, existing mapping candidates, and a capped truncated sample (`max_sample_rows`, default `5`, cell text truncated to 80 chars) are included in local Ollama prompts.
5. **Zero External Telemetry:** Neither the FastAPI backend nor the React frontend includes analytics SDKs, crash reporters, external CDNs, or outbound beacons.

---

## 2. Financial Integrity Boundaries for Local AI

- **No Direct Database Writes:** `LocalAIService` has zero write paths to `transactions`, `cash_flow_entries`, `budgets`, `budget_lines`, or `accounts`.
- **Strict Separation of AI Suggestions vs. Confirmed Mappings:** AI column suggestions are stored exclusively in `import_jobs.ai_suggested_mapping` and `import_jobs.ai_assistance_metadata`, never overwriting `import_jobs.column_mapping` without explicit user review and confirmation.
- **Hallucination Stripping & Strict Pydantic Validation:** Every LLM JSON response is validated against strict Pydantic schemas; any suggested source column not present verbatim in the uploaded headers or any non-existent target field is stripped deterministically.
- **Deterministic Final Authority:** Decimal parsing (`ROUND_HALF_UP`), ambiguous date refusal (`AMBIGUOUS_DATE_FORMAT`), missing currency enforcement (`MISSING_CURRENCY`), duplicate protection, and per-currency reconciliation cannot be bypassed by AI output.

---

## 3. Destructive Data Management Safeguards

| Control | Clear Financial Data | Reset Demo Data | Full Workspace Reset |
| --- | --- | --- | --- |
| **Role Required** | `owner` or `admin` | `owner` or `admin` | `owner` or `admin` |
| **Tenant Scope** | Active `company_id` only | Active `company_id` only (`is_demo == True` strictly enforced) | Active `company_id` only |
| **Confirmation** | Checkbox + exact phrase `CLEAR <Company>` | Checkbox + exact phrase `RESET DEMO DATA` | Checkbox + exact phrase `RESET <Company>` + **Password Re-Authentication** |
| **Pre-Operation Local Backup** | Mandatory (redacted JSON in `storage/backups/`) | Mandatory (redacted JSON) | Mandatory (redacted JSON) |
| **Concurrent Import/Sync Lock** | Blocks with HTTP `409 Conflict` | Blocks with HTTP `409 Conflict` | Blocks with HTTP `409 Conflict` |
| **Atomicity** | Transactional nested savepoint | Transactional nested savepoint | Transactional nested savepoint |
| **Audit Trail** | Preserved in `data_management_audit_logs` + `import_jobs` | Preserved in `data_management_audit_logs` | Preserved in `data_management_audit_logs` |

---

## 4. Credential, Backup & Network Security

- **Passwords:** PBKDF2-HMAC-SHA256 (`310,000` iterations) with per-user random salt and constant-time verification (`hmac.compare_digest`).
- **SQL Connector Secrets:** Encrypted at rest using Fernet (`ENCRYPTION_KEY`) in `data_sources.encrypted_config` and **automatically redacted** (`redact_connection_config`) in all API responses and local JSON backups (`storage/backups/*.json`).
- **Network Surface:**
  - Production `docker-compose.prod.yml` isolates PostgreSQL and Ollama on an internal-only Docker bridge network (`smartledger_internal`) with zero host port mappings.
  - Development `docker-compose.yml` binds ports strictly to `127.0.0.1` (`5433`, `8001`, `5173`, and optional `11434`).
  - Place an internal company TLS reverse proxy (Nginx / Caddy / Traefik with internal CA cert) in front of ports `5173`/`8001` when serving across the private company LAN.

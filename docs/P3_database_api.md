> **SUPERSEDED** — المرجع الحالي: v1.3 + v1.4 + v1.5 (docs/RUNBOOK.md, docs/api.md). الملف ده تاريخي.

# P3 — قاعدة البيانات والـ API والموافقات والتقرير (كل الشغل)
**الفرع:** `feature/agent-database-api` | **اليوم:** الخميس 10 ديسمبر (الليلة: الأربعاء 22:00–23:30)
**مهمتك:** حفظ كل run وتشغيله وعرضه بأمان، وسير الموافقات، والـ Chat والسيناريوهات والتقرير PDF.

## برومبت Antigravity
```
Read docs/TEAM_PARALLEL_DEVELOPMENT_GUIDE.md. You are PERSON 3 on branch feature/agent-database-api.
This is a ONE-DAY build; my task list below overrides the 10-day schedule, not the security or ownership rules.
First inspect the repo (git status, existing files, alembic head, merged contracts), then show me your plan.
Do not edit anything until I approve.
[الصق باقي الملف ده]
```

## الملفات اللي هتبنيها
`models/cfo_agent.py`, `schemas/cfo_agent.py`, `api/v1/cfo_agent.py`, `services/cfo_agent/repository.py`, `approval_service.py`, `report.py`, `alembic/versions/202612xx_0004_cfo_agent_tables.py`.
تعديل محدود: `main.py` (import + `include_router` بس)، `models/__init__.py` و`schemas/__init__.py` (export).
مراجع للقراءة: `deps.py`, `security.py`, `database.py`, `models/{base,company,audit}.py`, `services/data_management.py`, `contracts.py`, `runtime.py`, `tool_registry.py`, migrations القديمة.

## قواعد التنفيذ (جزء من الشغل)
- كل endpoint: JWT + `get_tenant_context`. القراءة لـ viewer فما فوق، الإنشاء/الـ Chat/الـ cancel بـ `require_write_role`، والموافقة/الرفض/الحذف بـ `require_admin_role`.
- كل query فيها `company_id == ctx.company.id`. run أو approval شركة تانية = 404. مفيش `company_id` مقبول من الـ body أو الـ query.
- الجداول إضافية فقط (migration تنزل على 20261208_0003) وتشتغل على SQLite وPostgreSQL 16. مفيش تعديل في جداول موجودة، ولا reset.
- الباك على 8001. أي exception ← `failed` برسالة بدون أسرار.
- الـ Agent مبيعدّلش transactions/cash_flow_entries/accounts/budgets/budget_lines. الموافقة بتسجل قرار وبتنفذ إجراء آمن بس (تحت).

## الليلة
- `alembic heads` = `20261208_0003`. شغّل الباك على 8001 واتأكد `/docs`.
- افتح `models/audit.py`: هل `DataManagementAuditLog` يقبل action جديد؟ لو لأ، الأثر = جدول الـ run نفسه + logger بدون أسرار (من غير تعديل جدول موجود).
- جرّب `reportlab` الموجود بالعربي (خط DejaVu). لو الحروف مش بتتشكل صح، اطلب من الـ Tech Lead موافقة على `arabic-reshaper` + `python-bidi` وابعت RAM/size.
- استلم `contracts.py` v1.1.

## الجداول (كلها `UUIDPrimaryKeyMixin, TimestampMixin, Base`، وكل جدول فيه `company_id` FK `ON DELETE CASCADE` + index)
| الجدول | الحقول |
|---|---|
| `cfo_agent_runs` | `created_by_user_id, objective, currency, period_start, period_end, decision (JSON), status (queued/running/completed/failed/cancelled), execution_mode, model_name, step_count, tool_call_count, executive_summary, result (JSON: RunResult كامل), error_message, warning_message, started_at, completed_at, cancel_requested` |
| `cfo_agent_plan_steps` | `run_id, step_index, title, status (pending/running/completed/skipped/failed), rationale, started_at, completed_at` |
| `cfo_agent_tool_calls` | `run_id, step_index, evidence_id (E1..), tool_name, input_payload, output_summary, output_payload, ok, error_code, elapsed_ms` |
| `cfo_agent_agent_messages` | `run_id, role, round_no, decision, stance, claim, confidence, objection_to_me, evidence_ids (JSON), accepted, original_text, rejection_errors (JSON), replaced_text` |
| `cfo_agent_findings` | `run_id, severity, category, title, detail, currency, period_start, period_end, evidence_payload` |
| `cfo_agent_recommendations` | `run_id, finding_id (nullable), priority, action_type, title, rationale, requires_approval, proposed_payload, status (proposed/pending_approval/approved/rejected)` |
| `cfo_agent_approvals` | `run_id, recommendation_id (unique), status (pending/approved/rejected), requested_by_user_id, decided_by_user_id, decision_note, decided_at, executed_at, execution_result (JSON)` |
| `cfo_agent_chat_messages` | `user_id, question, question_type, answer, evidence_ids, abstained, missing (JSON), currency, period_start, period_end` |
- **Partial unique index** على `cfo_agent_runs(company_id)` حيث `status IN ('queued','running')` عشان الـ 409 مايبقاش فيه race.
- JSON عام يشتغل على الاتنين. تحديث `result` أثناء التقدم باستبدال الـ dict كامل أو `flag_modified`.
- `repository.py`: حفظ/تحميل الـ run بكل جداوله وتحويله لـ `RunResult`.

## الـ API (`/api/v1/cfo-agent`)
| Method | Path | الصلاحية | الغرض |
|---|---|---|---|
| GET | `/tools` | `get_tenant_context` | الأدوات المسجلة ووصفها |
| POST | `/runs` | `require_write_role` | إطلاق run (يرجع id فورًا) |
| GET | `/runs` | `get_tenant_context` | سجل الـ runs (pagination) |
| GET | `/runs/{id}` | `get_tenant_context` | تفاصيل كاملة (steps, tool_calls, findings, recommendations, approvals, agents, verifier_events, memo, waterfall) |
| POST | `/runs/{id}/cancel` | `require_write_role` | طلب إلغاء run شغال |
| DELETE | `/runs/{id}` | `require_admin_role` | حذف run (بجداوله) |
| GET | `/runs/{id}/evidence/{eid}` | `get_tenant_context` | الأداة والمعاملات والنتيجة والصفوف |
| GET | `/runs/{id}/report` | `get_tenant_context` | تقرير PDF |
| POST | `/chat` | `require_write_role` | سؤال CFO Chat |
| GET | `/chat/history` | `get_tenant_context` | سجل المحادثة |
| POST | `/scenarios/{type}` | `get_tenant_context` | `forecast / monte_carlo / what_if / sensitivity / lp / pareto / spc / roi` عن طريق الـ registry بدون LLM |
| GET | `/insights` | `get_tenant_context` | أهم 3 ملاحظات |
| GET | `/approvals` | `get_tenant_context` | قائمة الموافقات (`status=pending\|approved\|rejected`) |
| POST | `/approvals/{id}/decision` | `require_admin_role` | `decision: approve\|reject` + `decision_note` |

- **Validation على POST /runs:** السؤال مش فاضي وطوله محدود، العملة 3 حروف، `end ≥ start`، الفترة ≤ 366 يوم، `change_pct` بين −100 و100. `demo_plant_wrong_number` يتجاهل لو `cfo_agent_demo_mode=false`.
- `schemas/cfo_agent.py` يستورد `RunResult/ChatResponse` من `contracts.py` ومايعيدش تعريفهم.

## الجدول الزمني
| الوقت | التاسك |
|---|---|
| 09–11 | الموديلات الـ 8 + migration 0004 + `alembic upgrade head` على SQLite وPostgres 5433 |
| 11–13 | الـ router بـ runner وهمي (`GET/POST runs`, `/tools`) + تسجيل في `main.py` |
| 13–15 | التشغيل الحقيقي: `BackgroundTasks` بـ `SessionLocal` جديدة، إعادة بناء `TenantContext`، `on_progress`, `should_cancel` |
| 15–16:30 | الأمان والـ trace: العزل، الصلاحيات، 409، الـ run العالق، الـ audit |
| 16:30–17:30 | `approval_service.py` + `/approvals` + `/decision` + cancel + delete |
| 17:30–18:30 | `/chat` و`/chat/history` و`/insights` و`/evidence` |
| 18:30–19:30 | `/scenarios/{type}` و`report.py` + `/report` |
| 19:30–20:00 | تشطيب، OpenAPI، التأكد من Docker على 8001/5173/5433 |

## تفاصيل التشغيل
- `BackgroundTasks` بـ `SessionLocal` **جديدة** (مش session الطلب). إعادة بناء `TenantContext` من company_id وuser_id الموثقين.
- `on_progress` يحدّث `steps` وجدول `plan_steps/tool_calls` عشان الـ polling يشوف التقدم. `should_cancel` يقرا `cancel_requested`.
- **run واحد شغال لكل شركة:** التاني ياخد 409. لو فيه import شغال (`company_import_guard`) ← 409 بسبب واضح.
- **run عالق:** في `POST /runs` و`GET /runs/{id}` أي run في `queued/running` أقدم من `cfo_agent_run_timeout_seconds` يتحول `failed` برسالة واضحة (من غير لمس `lifespan`).
- سطر audit لكل إنشاء run ولكل قرار موافقة، فيه user وcompany وrun/approval id.
- `formula_version` والوقت والفترة والعملة جوه `result`.

## الموافقات (إيه اللي بيتنفذ بعد الموافقة)
- الانتقال `pending → approved | rejected` مرة واحدة، والتكرار ← 409، approval شركة تانية ← 404. القرار بيتسجل في `cfo_agent_approvals` والـ audit، ويحدّث حالة الـ recommendation.
- عند `approve` بيتنفذ إجراء **آمن** وبيتخزن في `execution_result`، من غير ما يتعدّل ledger:
| `action_type` | التنفيذ |
|---|---|
| `flag_transactions_for_review` | حفظ قايمة معرفات المعاملات للمراجعة في `execution_result` (من غير تعديل المعاملات) |
| `create_budget_alert` | حفظ تنبيه بالحد والفئة في `execution_result` |
| `export_audit_pack` | توليد تقرير PDF للـ run وحفظ مساره |
| `review_vendor_contract` / `propose_adjustment` | حفظ مذكرة مقترحة (نص + أرقام) للمراجعة البشرية |
- `reject`: بيسجل السبب فقط.

## التقرير PDF (`report.py`)
بـ `reportlab`: ملخص تنفيذي، المؤشرات، رسم الـ Waterfall، جدول الانحرافات، memo الـ Boardroom (اتفاق/خلاف/افتراضات/ثقة)، جودة البيانات، الفترة والعملة، وتنبيه "مساعدة تحليلية وليست استشارة مالية معتمدة". كل رقم من نتائج الأدوات.

## بوابة العبور
- migration ينجح على قاعدتين. كل الـ endpoints شغالة في `/docs` بالصلاحيات الصح.
- شركة تانية تاخد 404، `viewer` ياخد 403 عند الإنشاء/الموافقة، `analyst` يشغّل بس مايوافقش.
- الـ Dashboard القديم يعمل زي ما هو، وpytest القديم بدون فشل جديد.

## في الديمو
بتتكلم في 0:30–1:15 (استيراد البيانات والجودة).

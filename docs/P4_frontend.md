> **SUPERSEDED** — المرجع الحالي: v1.3 + v1.4 + v1.5 (docs/RUNBOOK.md, docs/api.md). الملف ده تاريخي.

# P4 — الواجهة (كل الشغل)
**الفرع:** `feature/cfo-agent-frontend` | **اليوم:** الخميس 10 ديسمبر (الليلة: الأربعاء 22:00–23:30)
**مهمتك:** صفحة `/cfo-agent` كاملة: السؤال، الخطوات، الأدلة، الـ Boardroom، الـ Chat، الموافقات، Scenario Lab، والتقرير. React 18 + TypeScript + Tailwind + Recharts.

## برومبت Antigravity
```
Read docs/TEAM_PARALLEL_DEVELOPMENT_GUIDE.md. You are PERSON 4 on branch feature/cfo-agent-frontend.
This is a ONE-DAY build; my task list below overrides the 10-day schedule, not the security or ownership rules.
First inspect the repo (git status, existing files, alembic head, merged contracts), then show me your plan.
Do not edit anything until I approve.
[الصق باقي الملف ده]
```

## الملفات اللي هتبنيها
- `pages/CFOAgentPage.tsx`
- `components/cfo_agent/`: `ObjectiveLauncher`, `AgentPlanTimeline`, `ToolCallsPanel`, `FindingsPanel`, `RecommendationsApprovalQueue`, `RunHistoryList`, `WaterfallChart`, `BoardroomPanel`, `EvidenceDrawer`, `ChatPanel`, `ScenarioLab`, `InsightsCard`, `ReportPreview`, `mockAgentApi.ts`.
- تعديل إضافة: `App.tsx` (route `/cfo-agent` داخل `AppShell`)، `Sidebar.tsx` (NAV_ITEMS)، `types/api.ts`، `lib/api.ts`.
- مراجع لإعادة الاستخدام: `components/ui/*` (Badge, KpiCard, Overlays, States), `PageHeader`, `AppContext`, `AuthContext`, `lib/format.ts`, وأسلوب `DataManagementPanel/LocalAIManagementPanel`.

## قواعد التنفيذ (جزء من الشغل)
- مفيش dependency جديدة (Recharts موجود). الصفحات القديمة مبتتغيرش.
- النص العربي `dir="auto"`، والإشارات ▲▼ مع اللون (مش اللون لوحده).
- كل رقم يتعرض معاه الفترة والعملة، وكل رقم يفتح دليله في `EvidenceDrawer`.
- الأرقام بالجنيه الكامل من الـ API وتتعرض بالألف في الرسوم.
- أدوار الـ UI: `viewer` يقرا بس (زر التشغيل والموافقة مقفولين)، `analyst` يشغّل، `admin/owner` يوافق ويرفض ويحذف.
- تنبيه ثابت: "النتائج مساعدة تحليلية وليست استشارة مالية معتمدة".

## الأنواع (من العقد v1.1، حرفيًا)
`CFOAgentRunCreateRequest` (`objective, start_date, end_date, currency, allow_deterministic_fallback, decision?, demo_plant_wrong_number?`), `CFOAgentRunSummary`, `CFOAgentRunDetail` / `RunResult` (`execution_mode, period, previous_period, steps, tool_calls, waterfall (type: start|delta|end), findings, recommendations, agents, verifier_events, memo, insights, warnings`), `CFOAgentApprovalItem`, `CFOAgentApprovalDecisionRequest` (`decision: "approve"|"reject"`, `decision_note?`), `ChatResponse`, `ScenarioResult` (= `ToolResult`).

## الجدول
| الوقت | التاسك |
|---|---|
| الليلة + 09–11 | الأنواع + `mockAgentApi.ts` بأرقام Delta + Route + Sidebar، والصفحة تفتح على الـ mock |
| 11–13 | `ObjectiveLauncher`, `AgentPlanTimeline`, `ToolCallsPanel`, `FindingsPanel`, `EvidenceDrawer` |
| 13–15 | الربط الحقيقي (`listRuns/getRun/createRun/cancelRun/deleteRun`) + polling + مفتاح mock/حقيقي |
| 15–17 | `WaterfallChart` + `BoardroomPanel` + Verifier panel + memo |
| 17–18 | `RecommendationsApprovalQueue` + `RunHistoryList` + `InsightsCard` |
| 18–19:30 | `ChatPanel` + `ScenarioLab` (What-if، Monte Carlo، Forecast، LP، Pareto/SPC) |
| 19:30–20 | `ReportPreview` + الحالات (تحميل/خطأ/فاضي/AI معطّل) + `typecheck` و`build` |

## التفاصيل
**`ObjectiveLauncher`:** سؤال، فترة، عملة، زر تشغيل، وزرّين جاهزين: "ليه الربح قل؟" (بدون decision) و"نقلل التسويق 15%؟" (`decision: {category: "Marketing", change_pct: -15}`). زر "إلغاء" للـ run الشغال.

**Polling:** كل 2.5 ث عن طريق `GET /runs/{id}` طول ما الحالة `queued/running`، ويقف عند `completed/failed/cancelled`، وبيتنظف لما تسيب الصفحة.

**`WaterfallChart` (Recharts، `type` start/delta/end):**
```ts
let running = 0;
const data = items.map((it) => {
  const v = Number(it.value) / 1000;            // العرض بالألف
  if (it.type === "start" || it.type === "end") {
    running = v; return { label: it.label, base: 0, bar: v, kind: "total" };
  }
  const start = running; running += v;
  return { label: it.label, base: Math.min(start, running), bar: Math.abs(v), kind: v >= 0 ? "up" : "down" };
});
// Bar stackId="w": الـ base شفاف، والـ bar ملون حسب kind. تجميع Admin+Salaries (+2) اختياري.
```

**`BoardroomPanel`:** كروت لكل وكيل (CFO, Growth, Risk, Operations): الدور، الموقف، الادعاء، الأدلة، الجولة، مقبول/مرفوض. كارت memo: التوصية، المتفق عليه، الخلاف، الافتراضات، الثقة، نسبة الإجماع. **Verifier panel:** من `verifier_events` يعرض الرقم المرفوض والسبب والنص البديل. **Demo tools:** زر "حقن رقم غلط" (يبعت `demo_plant_wrong_number: true`) بيظهر بـ `?demo=1` في الـ URL.

**`RecommendationsApprovalQueue`:** التوصيات مع الأولوية و`action_type` والمبرر، وطابور الموافقات (`pending/approved/rejected`) وأزرار الموافقة/الرفض مع `decision_note` للـ admin/owner، وعرض `execution_result` بعد الموافقة، وتأكيد قبل أي قرار.

**`RunHistoryList`:** آخر الـ runs مع الحالة والفترة، وفتح أي واحد، وحذف للـ admin.

**`InsightsCard`:** أهم 3 ملاحظات من `GET /insights` بأدلتها.

**`ChatPanel`:** مربع سؤال، ردود فيها نوع السؤال وأزرار الأدلة، وحالة الامتناع ("لا توجد بيانات كافية" + المطلوب)، وسجل المحادثة.

**`ScenarioLab`:**
- منزلقات What-if: تغيير التسويق، نمو الإيراد، تغيير الرواتب، ρ.
- histogram لـ Monte Carlo مع خط الهدف وP5/P50/P95 واحتمال عدم بلوغ الهدف.
- رسم Forecast بنطاق 80%، جدول LP (الحد، المخصص، العائد، الإجمالي، تحذير الافتراضات)، وبطاقات Pareto وSPC.
- كل ده من `POST /scenarios/{type}` وبيعرض الافتراضات اللي في `warnings`.

**`ReportPreview`:** معاينة الأقسام وزر تنزيل `GET /runs/{id}/report`.

**الحالات:** فاضي، تحميل، خطأ، بيانات غير كافية، بانر `deterministic_fallback` + `warnings`، وAI معطّل.

## بوابة العبور
- الصفحة تشتغل على الـ API الحقيقي من السؤال للـ memo، ومن التوصية للموافقة.
- كل رقم ظاهر يفتح دليله، والـ Chat والـ Scenario Lab شغالين.
- `npm run typecheck` و`npm run build` بدون أخطاء جديدة (الـ 3 فحوص frontend القديمة معروفة).
- الصفحات القديمة لم تتغير.

## في الديمو
بتتكلم في 1:15–2:00 (الـ Dashboard) وبتشغّل شاشة الـ Scenario Lab في 4:15–4:45 مع P2.

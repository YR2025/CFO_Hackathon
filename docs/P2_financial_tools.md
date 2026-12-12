> **SUPERSEDED** — المرجع الحالي: v1.3 + v1.4 + v1.5 (docs/RUNBOOK.md, docs/api.md). الملف ده تاريخي.

# P2 — الأدوات المالية (كل الشغل)
**الفرع:** `feature/financial-tools` | **اليوم:** الخميس 10 ديسمبر (الليلة: الأربعاء 22:00–23:30)
**مهمتك:** كل أدوات الحساب اللي بيستدعيها الوكلاء والـ API: قراءة فقط، بتلف الخدمات الموجودة (`FinancialAnalyticsService`, `reports.build_report`, استعلامات SQLAlchemy)، ومفيش حساب مالي مكرر. الـ LLM مبيحسبش، والأرقام كلها منك.

## برومبت Antigravity
```
Read docs/TEAM_PARALLEL_DEVELOPMENT_GUIDE.md. You are PERSON 2 on branch feature/financial-tools.
This is a ONE-DAY build; my task list below overrides the 10-day schedule, not the security or ownership rules.
First inspect the repo (git status, existing files, alembic head, merged contracts), then show me your plan.
Do not edit anything until I approve.
[الصق باقي الملف ده]
```

## الملفات اللي هتبنيها
`backend/app/services/cfo_agent/`: `tool_registry.py`, `tool_schemas.py`, و`tools/`: `__init__.py`, `overview_tools.py`, `revenue_expense_tools.py`, `cashflow_budget_tools.py`, `pnl_and_comparison_tools.py`, `transaction_tools.py`, `dimensions_and_quality_tools.py`, `waterfall_tools.py`, `scenario_tools.py`, `stats_tools.py`.
مراجع للقراءة: `analytics.py`, `reports.py`, `api/v1/transactions.py`, `models/*`, `deps.py`, `contracts.py` (P1).

## قواعد التنفيذ (جزء من الشغل)
- كل أداة بتاخد `(db, ctx, args)`، و`company_id` من `ctx.company.id` فقط. مفيش `company_id` في أي input، وكل input بـ Pydantic v2 `extra="forbid"`.
- `status="posted"` افتراضي إلا أداة جودة البيانات. عملة واحدة في كل استدعاء (مفيش جمع عملات).
- المبالغ Decimal كنص بخانتين (`"1234.56"`)، والنسب نفس الشكل. أساس صفر ← `null` + warning.
- كل أداة ترجع `ToolResult` فيها العملة والفترة و`evidence`. أي خطأ ← `ToolResult(ok=False, error_code, error_message)` مش exception.
- مخرج مختصر (أعلى 10 صفوف) عشان ميضربش حد الـ 1,500 token.
- الأسماء لازم تطابق `TOOL_NAMES` في `contracts.py`.
- مفيش dependency جديدة: Holt والـ LP والـ Monte Carlo بـ Python نقي (`random`, `statistics`, `decimal`).

## الليلة
- اقرا توقيع `get_overview`, `get_expense_analytics`, `get_budget_vs_actual`, `get_revenue_analytics`, `get_cash_flow_analytics` وشكل الرد.
- **التقسيم المتاح: department ولا category؟** لو category بس، P5 يسمي الفئات (Marketing, Operations, IT, Admin, Salaries). ابعت النتيجة لـ P1 وP5.
- استلم `contracts.py` v1.1.

## الجدول
| الوقت | التاسك |
|---|---|
| 09–10 | `tool_registry.py` + `tool_schemas.py` + `PeriodArgs` |
| 10–12 | `get_executive_overview`, `compare_periods`, `get_waterfall` |
| 12–13 | `get_expense_breakdown`, `get_budget_variance` |
| 13–14:30 | `simulate_change`, `get_revenue_breakdown` |
| 14:30–16 | `get_cash_flow_analysis`, `get_pnl_summary`, `inspect_data_quality` |
| 16–17:30 | `search_transactions`, `get_transaction_detail`, `get_company_dimensions` |
| 17:30–18:30 | `budget_optimize` (LP), `monte_carlo` |
| 18:30–19:30 | `forecast`, `what_if`, `sensitivity`, `roi_analysis` |
| 19:30–20:00 | `pareto`, `spc_check` |
> الدمج الأول 13:00 محتاج: overview, compare, expenses, variance, waterfall. لو الاتنين التانيين خلصوا بدري اشتغل على اللي بعدهم.

## السجل `tool_registry.py`
`ToolRegistry.register`, `list` (اسم + وصف + schema للـ `GET /tools`), `execute_tool(db, ctx, name, raw_args)`: يتحقق من الـ args، يحقن الـ ctx، يمسك الأخطاء، يرجع `ToolResult`. اسم مش مسجل ← `error_code="unknown_tool"`.

## الأدوات
**أساسية (تلف خدمات موجودة):**
| الأداة | بتلف | المدخلات | بترجع |
|---|---|---|---|
| `get_executive_overview` | `get_overview` | start, end, currency | إيراد، مصروف، ربح تشغيلي، صافي، هامش، رصيد نقدي |
| `get_revenue_breakdown` | `get_revenue_analytics` | start, end, currency | الإيراد حسب الفئة/الفترة |
| `get_expense_breakdown` | `get_expense_analytics` | start, end, currency | كل فئة ومبلغها ونسبتها (Expense Mix) |
| `get_cash_flow_analysis` | `get_cash_flow_analytics` | start, end, currency | رصيد نقدي حقيقي (opening_balance + CashFlowEntry)، ولا تستنتج النقدية من الإيراد |
| `get_budget_variance` | `get_budget_vs_actual` | start, end, currency | فعلي، موازنة، فرق، %، مفضّل/غير مفضّل |
| `get_pnl_summary` | `reports.build_report("profit_and_loss")` | start, end, currency | ملخص الأرباح والخسائر |
| `search_transactions` | نفس فلاتر `transactions.py` | تاريخ، فئة، قسم، status، حد أقصى للصفوف | أعلى N صفوف (افتراضي posted) |
| `get_transaction_detail` | نفس منطق `get_transaction_detail` | transaction_id | تفاصيل المعاملة |
| `get_company_dimensions` | قراءة | — | Department, Category, Account, Customer, Vendor للشركة |
| `inspect_data_quality` | قراءة `DataSource, ImportJob, ImportErrorRecord` | start, end | عدد draft/void/pending، غير المصنف، العملات المتعددة، أخطاء الاستيراد |

**تحليلية:**
| الأداة | المدخلات | بترجع |
|---|---|---|
| `compare_periods` | `PeriodArgs` + `metric_scope` (revenue/expenses/profit/category) | القيمتين، الفرق، النسبة |
| `get_waterfall` | `PeriodArgs` | بداية، إيراد، كل فئة لوحدها، نهاية. كل عنصر: `label, type (start/delta/end), value, evidence` |
| `simulate_change` | `category, change_pct, period, revenue_coefficient=0` | baseline، التغيير بالجنيه، الربح الجديد |
| `forecast` | `metric, n, series` | قيم متوقعة + نطاق 80% |
| `monte_carlo` | `params, n=5000, seed=42, target` | median, p5, p95, prob_below_target |
| `sensitivity` | `params` | أثر كل متغير ±10% على الربح مرتب |
| `what_if` | `changes` | الإيراد/الربح الجديد |
| `budget_optimize` | قنوات + إجمالي | توزيع أمثل + العائد |
| `roi_analysis` | `channel, return_coefficient` | عائد/تكلفة بمعامل مفترض |
| `pareto` | `metric, dim` | ترتيب 80/20 |
| `spc_check` | `series` | حدود I-MR ونقاط شاذة |

### تفاصيل الحسابات
**Waterfall:** مساهمة الفئة = −(الحالي − السابق) والترتيب من الأكثر سلبية. assert: ربح السابق + المساهمات = ربح الحالي (فرق 0.01). المتوقع (ديسمبر ضد نوفمبر): 353,000 ← +35,000 إيراد ← −61,000 Marketing ← −24,000 Operations ← −6,000 IT ← +1,000 Admin ← +1,000 Salaries ← 299,000.

**simulate_change:** ضرب في النسبة على أرقام الخدمات. المتوقع: Marketing 214,000.00 × 15% = **32,100.00**. الافتراض (`revenue_coefficient`) في `warnings`.

**What-if / Sensitivity:** `R' = R(1+g) + ρ(M'−M)`، `M' = M(1+m)`، `P' = R' − (M' + S(1+s) + O)`. ρ افتراض ظاهر (قيمة مبدئية 1.6)، و`sensitivity` تغيّر كل متغير ±10% وترتب الأثر.

**Forecast (Holt، بدون statsmodels):**
`L_t = α·y_t + (1−α)(L_{t−1}+T_{t−1})`, `T_t = β(L_t−L_{t−1}) + (1−β)T_{t−1}`, `ŷ_{t+h} = L_t + h·T_t`, `CI80 = ŷ ± 1.2816·σ_e·√h` (σ_e = انحراف البواقي). α وβ بقيم افتراضية ثابتة (مثلًا 0.5 و0.3) تتكتب في `warnings`، والنطاق تقريبي.

**Pareto:** رتب تنازليًا، النسبة التراكمية، أهم البنود حتى 80%.
**SPC (I-MR):** `UCL/LCL = x̄ ± 2.66·MR̄`, `MR_i = |x_i − x_{i−1}|`. الحدود من الشهور اللي قبل الشهر المفحوص. أي نقطة برا = تنبيه.
**roi_analysis:** عائد/تكلفة بمعامل مفترض ظاهر في `warnings`.

**LP (بدون مكتبة):**
```python
from decimal import Decimal
def optimize_budget(channels, total):
    # channels: [(name, return_per_unit, low, high)] as Decimal
    alloc = {n: lo for n, _, lo, _ in channels}
    left = total - sum(alloc.values())
    if left < 0:
        return None  # infeasible -> error_code="infeasible"
    for n, r, lo, hi in sorted(channels, key=lambda c: c[1], reverse=True):
        if r <= 0:
            break
        add = min(hi - lo, left)
        alloc[n] += add
        left -= add
    return alloc, sum(alloc[n] * r for n, r, _, _ in channels)
```
القنوات: رقمية 2.9 (40–90)، شراكات 3.4 (30–100)، فعاليات 1.8 (20–60)، الإجمالي 215. **المتوقع 90/100/25 والعائد +646.** الـ greedy صالح لقيد ميزانية واحد مع حدود فقط (اكتب ده في الـ docstring وفي `warnings`). معاملات العائد افتراضات توضيحية. Shadow price = 1.8. حدود دنيا أكبر من الإجمالي ← `infeasible` مع السبب.

**Monte Carlo:**
```python
import random, statistics
def monte_carlo(r_mean, r_sd, e_mean, e_sd, target, n=5000, seed=42):
    rng = random.Random(seed)
    p = sorted(rng.gauss(r_mean, r_sd) - rng.gauss(e_mean, e_sd) for _ in range(n))
    return {"median": statistics.median(p), "p5": p[int(0.05*n)], "p95": p[int(0.95*n)],
            "prob_below_target": sum(x < target for x in p) / n}
```
المتوسط = قيمة آخر شهر، σ من التغيرات الشهرية لـ 12 شهر، التحويل من Decimal لـ float عند الحدود بس، والمخرج strings. الأرقام (مثل 359 و27%) بتطلع من التشغيل، مش بتتكتب في الكود.

## بوابة العبور
- كل أداة مطابقة لـ `FinancialAnalyticsService` بفرق 0.01 على الأكثر.
- شركة تانية مش بتشوف أي بيانات، وعملتين متعزلتين.
- لا تعديل في `analytics.py` ولا `reports.py`.
- LP = 90/100/25، وMonte Carlo ثابت بنفس الـ seed.

## في الديمو
بتتكلم في 4:15–4:45 (LP، ومعاه Monte Carlo وWhat-if).

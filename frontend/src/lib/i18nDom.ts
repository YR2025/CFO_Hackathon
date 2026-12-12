import type { AppLanguage } from "./i18n";

/**
 * Comprehensive UI dictionary for full-app Arabic (RTL) mode.
 * Keys are trimmed English UI strings; values are Arabic translations.
 * Technical identifiers, currency codes (EGP/USD/...), and numeric outputs are left untouched.
 */
const EN_TO_AR: Record<string, string> = {
  // Navigation & Global Chrome
  "Overview": "نظرة عامة",
  "Revenue": "الإيرادات",
  "Expenses": "المصروفات",
  "Cash Flow": "التدفق النقدي",
  "Budget vs Actual": "الميزانية مقابل الفعلي",
  "Transactions": "المعاملات",
  "Data Sources": "مصادر البيانات",
  "Reports": "التقارير",
  "CFO Agent": "وكيل المدير المالي",
  "Settings": "الإعدادات",
  "Financial Intelligence": "الذكاء المالي",
  "Sign out": "تسجيل الخروج",
  "Refresh": "تحديث",
  "Period": "الفترة",
  "Reporting Period": "فترة التقرير",
  "Custom Range": "فترة مخصصة",
  "Start": "من",
  "End": "إلى",
  "Apply Range": "تطبيق الفترة",
  "Notifications": "الإشعارات",
  "Ingestion & Sync Activity": "نشاط الاستيراد والمزامنة",
  "View all": "عرض الكل",
  "No recent sync events.": "لا توجد عمليات مزامنة حديثة.",
  "Company & User Settings": "إعدادات الشركة والمستخدم",
  "FY 2026 (Full Year)": "السنة المالية 2026 (كاملة)",
  "Q4 2026": "الربع الرابع 2026",
  "Q3 2026": "الربع الثالث 2026",
  "H2 2026": "النصف الثاني 2026",
  "H1 2026": "النصف الأول 2026",

  // Common Actions & States
  "Actions": "الإجراءات",
  "Action:": "الإجراء:",
  "Cancel": "إلغاء",
  "Confirm": "تأكيد",
  "Save": "حفظ",
  "Delete": "حذف",
  "Reset": "إعادة تعيين",
  "Close": "إغلاق",
  "Back": "رجوع",
  "Next": "التالي",
  "Apply": "تطبيق",
  "Loading...": "جارٍ التحميل...",
  "Search": "بحث",
  "Filter": "تصفية",
  "Clear": "مسح",
  "Export": "تصدير",
  "Import": "استيراد",
  "Upload": "رفع",
  "Download": "تنزيل",
  "Create": "إنشاء",
  "Update": "تحديث",
  "Edit": "تعديل",
  "Approve": "اعتماد",
  "Reject": "رفض",
  "Approved": "معتمد",
  "Rejected": "مرفوض",
  "Pending": "قيد الانتظار",
  "Completed": "مكتمل",
  "Failed": "فشل",
  "Running": "قيد التشغيل",
  "Cancelled": "ملغي",
  "Status": "الحالة",
  "Type": "النوع",
  "Date": "التاريخ",
  "Amount": "المبلغ",
  "Currency": "العملة",
  "Total": "الإجمالي",
  "Subtotal": "الإجمالي الفرعي",
  "Variance": "الانحراف",
  "Var %": "نسبة الانحراف",
  "Share %": "الحصة %",
  "Notes": "ملاحظات",
  "Description": "الوصف",
  "Name": "الاسم",
  "Item": "البند",
  "Month": "الشهر",
  "Section": "القسم",
  "Rank": "الترتيب",
  "Row": "الصف",
  "Source": "المصدر",
  "Category": "الفئة",
  "Department": "القسم",
  "Customer": "العميل",
  "Vendor": "المورد",
  "Counterparty": "الطرف المقابل",
  "Customer / Vendor": "العميل / المورد",
  "Classification": "التصنيف",
  "Direction": "الاتجاه",
  "Payment": "السداد",
  "Posting Status": "حالة الترحيل",
  "Posted": "مرحّل",
  "Draft": "مسودة",
  "Void": "ملغي",
  "Paid": "مدفوع",
  "Unpaid": "غير مدفوع",
  "Partially Paid": "مدفوع جزئياً",
  "Operating": "تشغيلي",
  "Non-Operating": "غير تشغيلي",
  "Yes": "نعم",
  "No": "لا",
  "None": "لا يوجد",
  "None recorded": "لا يوجد مسجل",
  "OK": "موافق",
  "Error:": "خطأ:",
  "Errors": "الأخطاء",
  "Warnings": "التحذيرات",
  "Valid": "صالح",
  "Imported": "تم الاستيراد",
  "Duplicates": "مكرر",

  // Overview, Revenue, Expenses, Cash Flow, Budget
  "Executive Overview": "نظرة تنفيذية عامة",
  "Total Revenue": "إجمالي الإيرادات",
  "Total Expenses": "إجمالي المصروفات",
  "Operating Profit": "الربح التشغيلي",
  "Net Profit": "صافي الربح",
  "Net Profit Margin": "هامش صافي الربح",
  "Cash Balance": "الرصيد النقدي",
  "Accounts Receivable": "الذمم المدينة",
  "Accounts Payable": "الذمم الدائنة",
  "Operating Revenue": "الإيرادات التشغيلية",
  "Operating Expenses": "المصروفات التشغيلية",
  "Non-Operating Expenses": "المصروفات غير التشغيلية",
  "Revenue vs Expenses & Net Profit": "الإيرادات مقابل المصروفات وصافي الربح",
  "Expenses by Department": "المصروفات حسب القسم",
  "Expenses by Category": "المصروفات حسب الفئة",
  "Expenses by Vendor": "المصروفات حسب المورد",
  "Revenue by Customer": "الإيرادات حسب العميل",
  "Revenue by Department": "الإيرادات حسب القسم",
  "Revenue by Product / Service": "الإيرادات حسب المنتج / الخدمة",
  "Revenue Trend": "اتجاه الإيرادات",
  "Revenue Trend Over Time": "اتجاه الإيرادات عبر الزمن",
  "Expense Trend Over Time": "اتجاه المصروفات عبر الزمن",
  "Recent Transactions": "أحدث المعاملات",
  "Latest posted entries in selected period": "أحدث القيود المرحلة في الفترة المحددة",
  "Data Source Freshness": "حداثة مصادر البيانات",
  "Auditable Ingestion Pipelines": "مسارات الاستيراد القابلة للتدقيق",
  "Uncollected Receivables": "مستحقات غير محصلة",
  "Outstanding Payables": "التزامات غير مسددة",
  "Avg Transaction Value": "متوسط قيمة المعاملة",
  "Mean posted revenue entry": "متوسط قيد الإيراد المرحّل",
  "Share of total posted expenses": "الحصة من إجمالي المصروفات المرحلة",
  "Revenue Transactions": "معاملات الإيرادات",
  "Expense Transactions": "معاملات المصروفات",
  "Opening Balance": "الرصيد الافتتاحي",
  "Cash Inflows": "التدفقات الداخلة",
  "Cash Outflows": "التدفقات الخارجة",
  "Net Cash Flow": "صافي التدفق النقدي",
  "Closing Balance": "الرصيد الختامي",
  "Opening + Net Cash Flow": "الافتتاحي + صافي التدفق النقدي",
  "Actual receipts": "المقبوضات الفعلية",
  "Actual disbursements": "المدفوعات الفعلية",
  "Inflows minus outflows": "الداخلة مطروحاً منها الخارجة",
  "Cash Flow Trend & Running Balance": "اتجاه التدفق النقدي والرصيد الجاري",
  "Detailed Cash Flow Entries": "تفاصيل قيود التدفق النقدي",
  "All Directions": "جميع الاتجاهات",
  "Inflows Only": "التدفقات الداخلة فقط",
  "Outflows Only": "التدفقات الخارجة فقط",
  "Actual Cash Basis vs Recognized Accrual Basis": "الأساس النقدي الفعلي مقابل أساس الاستحقاق",
  "Budget": "الميزانية",
  "Actual": "الفعلي",
  "Bud. Rev": "إيرادات الميزانية",
  "Act. Rev": "الإيرادات الفعلية",
  "Rev Var": "انحراف الإيرادات",
  "Bud. Exp": "مصروفات الميزانية",
  "Act. Exp": "المصروفات الفعلية",
  "Exp Var": "انحراف المصروفات",
  "Profit Var": "انحراف الربح",
  "Budget vs Actual Summary": "ملخص الميزانية مقابل الفعلي",
  "Monthly Comparison": "المقارنة الشهرية",
  "Variance by Department": "الانحرافات حسب القسم",
  "Variance by Category": "الانحرافات حسب الفئة",
  "Missing Budget Configuration": "إعداد الميزانية غير مكتمل",
  "Configure Budget": "إعداد الميزانية",
  "Manage Budgets": "إدارة الميزانيات",
  "Favorable": "ملائم",
  "Unfavorable": "غير ملائم",
  "No Budget": "بدون ميزانية",
  "On Target": "مطابق للهدف",
  "No data in selected period.": "لا توجد بيانات في الفترة المحددة.",
  "No breakdown records in selected period.": "لا توجد سجلات تفصيلية في الفترة المحددة.",

  // Transactions & Data Sources & Reports
  "Transactions Ledger": "دفتر المعاملات المالية",
  "Transaction Audit & Source Lineage": "تدقيق المعاملة وتتبع المصدر",
  "All Types": "جميع الأنواع",
  "All Categories": "جميع الفئات",
  "All Departments": "جميع الأقسام",
  "All Customers": "جميع العملاء",
  "All Vendors": "جميع الموردين",
  "All Revenue Categories": "جميع فئات الإيرادات",
  "All Expense Categories": "جميع فئات المصروفات",
  "All Data Sources": "جميع مصادر البيانات",
  "All Posting Statuses": "جميع حالات الترحيل",
  "All Payment Statuses": "جميع حالات السداد",
  "All Classifications": "جميع التصنيفات",
  "Open (Unpaid + Partial)": "مفتوح (غير مسدد + جزئي)",
  "No matching transactions": "لا توجد معاملات مطابقة",
  "Data Sources & Ingestion": "مصادر البيانات والاستيراد",
  "Upload Excel / CSV": "رفع ملف Excel / CSV",
  "Connect PostgreSQL / MySQL": "ربط PostgreSQL / MySQL",
  "Download Sample CSV Templates": "تنزيل قوالب CSV النموذجية",
  "Import & Sync History": "سجل الاستيراد والمزامنة",
  "Import Job Audit & Rejected Rows": "تدقيق مهمة الاستيراد والصفوف المرفوضة",
  "Safe Import Batch Rollback": "التراجع الآمن عن دفعة الاستيراد",
  "Delete Data Source": "حذف مصدر البيانات",
  "No data sources configured yet": "لم يتم إعداد مصادر بيانات بعد",
  "No data sources connected yet.": "لا توجد مصادر بيانات متصلة بعد.",
  "No import jobs recorded yet.": "لا توجد مهام استيراد مسجلة بعد.",
  "Flexible Financial Data Import Wizard": "معالج استيراد البيانات المالية المرن",
  "External Read-Only SQL Connector": "موصل قواعد بيانات SQL للقراءة فقط",
  "Select Target Financial Dataset Type": "اختر نوع مجموعة البيانات المالية المستهدفة",
  "Upload Excel (.xlsx, .xls) or CSV (.csv)": "رفع ملف Excel (.xlsx, .xls) أو CSV (.csv)",
  "Final Import Confirmation": "تأكيد الاستيراد النهائي",
  "Import Batch Completed": "اكتملت دفعة الاستيراد",
  "Financial Reports": "التقارير المالية",
  "Export CSV": "تصدير CSV",
  "Export PDF": "تصدير PDF",
  "Exporting...": "جارٍ التصدير...",
  "Generating PDF...": "جارٍ إنشاء PDF...",
  "Audit & Methodology Notes": "ملاحظات التدقيق والمنهجية",

  // Settings & Local AI & Data Management
  "Settings & Governance": "الإعدادات والحوكمة",
  "Company Profile & Tenants": "ملف الشركة والمستأجرين",
  "Departments": "الأقسام",
  "Revenue & Expense Categories": "فئات الإيرادات والمصروفات",
  "Budgets": "الميزانيات",
  "Data Management": "إدارة البيانات",
  "Local AI & Models": "الذكاء الاصطناعي المحلي والنماذج",
  "User Settings": "إعدادات المستخدم",
  "Active Company Profile": "ملف الشركة النشط",
  "Company Name": "اسم الشركة",
  "Base Currency": "العملة الأساسية",
  "Fiscal Year Start Month": "شهر بداية السنة المالية",
  "Industry": "القطاع",
  "Country": "الدولة",
  "Tax ID / Registration": "الرقم الضريبي / التسجيل",
  "Provision Live Company": "إنشاء شركة فعلية",
  "New Company Name": "اسم الشركة الجديدة",
  "Add Department": "إضافة قسم",
  "Add Financial Category": "إضافة فئة مالية",
  "Create Annual Monthly-Split Budget": "إنشاء ميزانية سنوية مقسمة شهرياً",
  "User Profile": "ملف المستخدم",
  "Full Name": "الاسم الكامل",
  "Job Title": "المسمى الوظيفي",
  "Work Email": "البريد الإلكتروني للعمل",
  "Local-First AI Data Preparation (Ollama)": "تجهيز البيانات بالذكاء الاصطناعي المحلي (Ollama)",
  "Test Ollama Connection": "اختبار اتصال Ollama",
  "Save Local AI Settings": "حفظ إعدادات الذكاء المحلي",
  "Local Ollama URL (localhost / Docker / LAN only)": "رابط Ollama المحلي (localhost / Docker / LAN فقط)",
  "Configured Model Name": "اسم النموذج المضبوط",
  "Installed models:": "النموذج/النماذج المثبتة:",
  "Hardware Presets": "إعدادات الأجهزة المسبقة",
  "Local Model Provisioning": "تجهيز النموذج المحلي",
  "Runtime & Memory-Aware Configuration": "إعدادات التشغيل واستهلاك الذاكرة",
  "Air-Gapped / Offline Model Import": "استيراد نموذج دون اتصال بالإنترنت",
  "A. Clear Financial Data": "أ. مسح البيانات المالية",
  "B. Reset Demo Data": "ب. إعادة تعيين بيانات التجربة",
  "C. Full Workspace Reset": "ج. إعادة ضبط مساحة العمل بالكامل",
  "Clear Financial Data": "مسح البيانات المالية",
  "Reset Demo Dataset": "إعادة تعيين بيانات التجربة",
  "Execute Full Workspace Reset": "تنفيذ إعادة ضبط مساحة العمل",
  "Create Local Backup Now": "إنشاء نسخة احتياطية محلية الآن",
  "DEMO WORKSPACE": "مساحة تجريبية",
  "LIVE WORKSPACE": "مساحة فعلية",
  "budget lines": "بنود الميزانية",
  "budgets": "الميزانيات",
  "cash flow entries": "قيود التدفق النقدي",
  "transactions": "المعاملات",
  "Ledger Only": "الدفاتر فقط",
  "Demo Only": "للتجربة فقط",
  "Re-Auth Required": "يتطلب إعادة المصادقة",
  "Re-enter Account Password": "أعد إدخال كلمة مرور الحساب",
  "Current password for re-authentication": "كلمة المرور الحالية لإعادة التحقق",
  "Every destructive operation operates strictly on this tenant, executes atomically, writes an immutable audit log, and archives a redacted local JSON backup first.":
    "كل عملية حذف تعمل حصرياً على هذه الشركة، وتُنفذ بشكل ذري مع كتابة سجل تدقيق غير قابل للتعديل وأرشفة نسخة احتياطية محلية أولاً.",
  "No budgets configured for this company.": "لا توجد ميزانيات معدة لهذه الشركة.",
  "No local backups created yet for this company.": "لا توجد نسخ احتياطية محلية لهذه الشركة بعد.",
  "No destructive or configuration audit events recorded yet.": "لا توجد أحداث تدقيق مسجلة بعد.",

  // CFO Agent Workspace
  "Autonomous CFO Agent": "وكيل المدير المالي الذكي",
  "Dashboard": "لوحة القيادة",
  "Investigation": "التحقيقات",
  "CFO Chat": "محادثة المدير المالي",
  "Scenario Lab": "مختبر السيناريوهات (OR)",
  "Approvals": "الاعتمادات",
  "Executive Report": "التقرير التنفيذي",
  "Launch CFO Investigation": "بدء تحقيق المدير المالي",
  "Proactive CFO Insights": "رؤى المدير المالي الاستباقية",
  "Registered Financial Tools": "الأدوات المالية المسجلة",
  "Findings": "النتائج والاكتشافات",
  "Recommendations": "التوصيات",
  "Boardroom": "مجلس الإدارة",
  "Tool Calls": "استدعاءات الأدوات",
  "Evidence": "الأدلة",
  "Evidence IDs:": "معرفات الأدلة:",
  "EVIDENCE-VERIFIED": "موثق بالأدلة",
  "SIMULATED": "محاكاة",
  "ACTUAL": "فعلي",
  "ESTIMATED": "تقديري",
  "UNCLASSIFIED": "غير مصنف",
  "Quick prompts:": "أسئلة سريعة:",
  "Ask a financial question in English or Arabic...": "اسأل سؤالاً مالياً بالعربية أو الإنجليزية...",
  "Send": "إرسال",
  "Pending Approvals": "الاعتمادات المعلقة",
  "Deterministic Mode:": "الوضع الحتمي:",
  "Executed using verified financial calculation tools without local LLM phrasing":
    "تم التنفيذ باستخدام أدوات الحساب المالي الموثقة بدون صياغة النموذج المحلي",
  "Executive Summary": "الملخص التنفيذي",
  "Elapsed:": "المدة:",
  "Zero spend variance across monthly differences; OLS slope cannot be computed.":
    "لا يوجد تباين في الإنفاق عبر الفروقات الشهرية؛ لا يمكن حساب ميل الانحدار الخطي.",
  "Requires Admin Approval": "يتطلب موافقة المسؤول",
  "Confirm approval decision": "تأكيد قرار الاعتماد",
  "Execution Result (Non-Ledger Safe Action)": "نتيجة التنفيذ (إجراء آمن خارج الدفاتر)",
  "Executive Report Sections": "أقسام التقرير التنفيذي",
  "Consensus": "نسبة الإجماع",
  "Agreed Points": "نقاط الاتفاق",
  "Disagreements": "نقاط الاختلاف",
  "Strongest Counter-Objection:": "أقوى اعتراض مضاد:",
  "Explicit Assumptions": "الافتراضات الصريحة",
  "Assumptions & Warnings": "الافتراضات والتحذيرات",
  "Driver": "المحرك",
  "Positive impact": "تأثير إيجابي",
  "Negative impact": "تأثير سلبي",
  "Baseline Profit": "الربح الأساسي",
  "What-If": "تحليل ماذا لو",
  "Monte Carlo": "محاكاة مونت كارلو",
  "Forecast": "التنبؤ",
  "LP Optimize": "تحسين الميزانية (LP)",
  "Sensitivity": "تحليل الحساسية",
  "Pareto 80/20": "تحليل باريتو 80/20",
  "SPC Anomaly": "مراقبة الشذوذ (SPC)",
  "ROI": "العائد على الاستثمار (ROI)",
  "Run Scenario": "تشغيل السيناريو",
  "Shock Delta %": "نسبة التغيير %",
  "Iterations (n)": "عدد المحاكاة (n)",
  "Profit Target": "الربح المستهدف",
  "Horizon (months)": "أفق التنبؤ (شهور)",
  "Total Budget": "إجمالي الميزانية",
  "Alpha (0..1)": "معامل ألفا (0..1)",
  "Beta (0..1)": "معامل بيتا (0..1)",
  "Seed": "البذرة العشوائية",
  "Mean": "المتوسط",
  "Median (P50)": "الوسيط (P50)",
  "P5 (Downside)": "المئين 5 (أسوأ سيناريو)",
  "P95 (Upside)": "المئين 95 (أفضل سيناريو)",
  "P(Profit < Target)": "احتمال (الربح < المستهدف)",
  "Min (Low)": "الحد الأدنى",
  "Max (High)": "الحد الأقصى",
  "CI80 Low": "حد الثقة 80% الأدنى",
  "CI80 High": "حد الثقة 80% الأعلى",
  "Optimal Allocation": "التوزيع الأمثل",
  "Shadow Price (+1 Unit)": "سعر الظل (+1 وحدة)",
  "Allocated / Total Budget": "المخصص / إجمالي الميزانية",
  "Binding": "مقيّد",
  "Cumulative %": "النسبة التراكمية %",
  "UCL": "حد التحكم الأعلى",
  "LCL": "حد التحكم الأقل",
  "Anomalies Detected": "الشذوذ المكتشف",
  "Estimated ROI %": "العائد على الاستثمار المتوقع %",
  "Total Swing": "إجمالي التذبذب",
  "No investigation selected": "لم يتم اختيار تحقيق",
  "No investigations run yet.": "لم يتم تشغيل أي تحقيقات بعد.",
  "No past investigations": "لا توجد تحقيقات سابقة",
  "No financial chat turns yet": "لا توجد محادثات مالية بعد",
  "No findings generated": "لم يتم توليد نتائج",
  "No recommendations in the selected investigation": "لا توجد توصيات في التحقيق المحدد",
  "No Boardroom deliberation available yet": "لا توجد مداولة مجلس إدارة متاحة بعد",
  "No tool calls recorded yet": "لم يتم تسجيل استدعاءات أدوات بعد",
  "No scenario executed yet": "لم يتم تشغيل أي سيناريو بعد",
  "No approvals match this filter": "لا توجد اعتمادات مطابقة للتصفية",
  "No proactive insights for this window": "لا توجد رؤى استباقية لهذه الفترة",
  "No profit bridge waterfall available": "لا يوجد جسر أرباح متاح",
  "No structured evidence items attached.": "لا توجد عناصر أدلة مهيكلة مرفقة.",
  "No explicit modeling assumptions": "لا توجد افتراضات نمذجة صريحة",
  "No unresolved disagreements": "لا توجد خلافات غير محلولة",
  "DEMO DATA": "بيانات تجريبية",
  "IMPORTED DATA": "بيانات مستوردة",
  "DEMO MODE:": "وضع التجربة:",

  // Login Page
  "Sign in to SmartLedger": "تسجيل الدخول إلى SmartLedger",
  "Create workspace": "إنشاء مساحة عمل",
  "Access your company ledgers and financial analytics.": "الوصول إلى دفاتر شركتك والتحليلات المالية.",
  "Provision a new isolated company workspace.": "إنشاء مساحة عمل معزولة جديدة للشركة.",
  "Email": "البريد الإلكتروني",
  "Password": "كلمة المرور",
  "Sign In": "تسجيل الدخول",
  "Create Account": "إنشاء حساب",
  "Signing in...": "جارٍ تسجيل الدخول...",
  "Launch Explicit Demo Workspace (EGP)": "تشغيل مساحة التجربة الجاهزة (EGP)",
  "Strict Multi-Tenant Isolation": "عزل صارم متعدد المستأجرين",
  "Deterministic Decimal Core": "محرك حسابات عشرية حتمي",
  "Local-First Privacy": "خصوصية محلية بالكامل",
};

const originalTextMap = new WeakMap<Text, string>();
const originalAttrMap = new WeakMap<Element, Record<string, string>>();

const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "CODE", "PRE", "SVG", "TEXTAREA"]);

function shouldSkipElement(el: Element | null): boolean {
  let cur: Element | null = el;
  while (cur) {
    if (SKIP_TAGS.has(cur.tagName)) return true;
    if (cur.classList?.contains("notranslate") || cur.classList?.contains("font-mono")) return true;
    cur = cur.parentElement;
  }
  return false;
}

function translateStringToAr(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed || !/[A-Za-z]/.test(trimmed)) return null;

  // Exact match
  const exact = EN_TO_AR[trimmed];
  if (exact) {
    const leading = raw.slice(0, raw.indexOf(trimmed));
    const trailing = raw.slice(raw.indexOf(trimmed) + trimmed.length);
    return `${leading}${exact}${trailing}`;
  }

  // Dynamic patterns
  let m: RegExpMatchArray | null;
  if ((m = trimmed.match(/^As of (\d{4}-\d{2}-\d{2})$/))) {
    return `حتى ${m[1]}`;
  }
  if ((m = trimmed.match(/^(\d+) rows imported(?:, (\d+) rejected)?\.?$/i))) {
    return m[2]
      ? `تم استيراد ${m[1]} صفاً، ورفض ${m[2]}.`
      : `تم استيراد ${m[1]} صفاً.`;
  }
  if ((m = trimmed.match(/^Step (\d+) of (\d+)$/i))) {
    return `الخطوة ${m[1]} من ${m[2]}`;
  }
  if ((m = trimmed.match(/^Showing (\d+)–(\d+) of (\d+)$/i))) {
    return `عرض ${m[1]}–${m[2]} من ${m[3]}`;
  }
  if ((m = trimmed.match(/^Page (\d+) of (\d+)$/i))) {
    return `صفحة ${m[1]} من ${m[2]}`;
  }
  if ((m = trimmed.match(/^Budget (.+?) · Actual (.+)$/))) {
    return `الميزانية ${m[1]} · الفعلي ${m[2]}`;
  }
  if ((m = trimmed.match(/^Operating:\s*(.+)$/))) {
    return `التشغيلي: ${m[1]}`;
  }
  if ((m = trimmed.match(/^Op Margin:\s*(.+)$/))) {
    return `هامش التشغيل: ${m[1]}`;
  }
  if ((m = trimmed.match(/^Net Non-Op:\s*(.+)$/))) {
    return `صافي غير التشغيلي: ${m[1]}`;
  }
  if ((m = trimmed.match(/^Active Workspace:\s*(.+)$/))) {
    return `مساحة العمل النشطة: ${m[1]}`;
  }
  if ((m = trimmed.match(/^Recent Local Backups \((\d+)\)$/))) {
    return `النسخ الاحتياطية المحلية (${m[1]})`;
  }
  if ((m = trimmed.match(/^Preserved Governance Audit Trail \((\d+)\)$/))) {
    return `سجل تدقيق الحوكمة المحفوظ (${m[1]})`;
  }
  if ((m = trimmed.match(/^Run Warnings \((\d+)\)$/))) {
    return `تنبيهات التشغيل (${m[1]})`;
  }
  if (/Local AI unavailable\/invalid|AgentActionEnvelope/i.test(trimmed)) {
    return "تم التحويل تلقائياً إلى الوضع الحتمي الموثق (مخرجات النموذج المحلي لم تطابق الصيغة المطلوبة).";
  }
  if (/Correlational OLS estimate only/i.test(trimmed)) {
    return "تقدير ارتباطي إحصائي فقط وليس سببياً؛ قد تتأثر الإيرادات بالموسمية أو عوامل أخرى.";
  }
  if (/Unreliable estimate/i.test(trimmed)) {
    return "تقدير إحصائي أولي: عدد نقاط البيانات المتاحة أقل من الحد المطلوب إحصائياً للثقة الكاملة.";
  }
  if (/Zero spend variance across monthly differences/i.test(trimmed)) {
    return "لا يوجد تباين في الإنفاق عبر الفروقات الشهرية؛ لا يمكن حساب ميل الانحدار.";
  }
  if (/Percentage change for ['"]?(\w+)['"]? is null/i.test(trimmed)) {
    return "نسبة التغير غير متاحة لأن قيمة الفترة الأساسية تساوي 0.00.";
  }
  if ((m = trimmed.match(/Additional posted transactions exist in ([A-Z]{3})\..*displays only ([A-Z]{3}) figures\.?/i))) {
    return `توجد معاملات مرحّلة أخرى بعملة ${m[1]}. يعزل النظام العملات بدقة ويعرض أرقام ${m[2]} فقط.`;
  }
  if (trimmed.includes(";") && trimmed.length > 25) {
    const parts = trimmed.split(";").map((p) => {
      const part = p.trim();
      return translateStringToAr(part) || part;
    });
    return parts.join(" — ");
  }
  if (trimmed.startsWith("— ") || trimmed.startsWith("- ")) {
    const inner = trimmed.slice(2).trim();
    const tInner = translateStringToAr(inner);
    if (tInner) return ` — ${tInner}`;
  }

  return null;
}

function processTextNode(node: Text, lang: AppLanguage): void {
  if (shouldSkipElement(node.parentElement)) return;
  if (lang === "en") {
    const orig = originalTextMap.get(node);
    if (orig !== undefined && node.nodeValue !== orig) {
      node.nodeValue = orig;
    }
    return;
  }

  const current = node.nodeValue ?? "";
  if (!originalTextMap.has(node)) {
    originalTextMap.set(node, current);
  }
  const source = originalTextMap.get(node) ?? current;
  const translated = translateStringToAr(source);
  if (translated && node.nodeValue !== translated) {
    node.nodeValue = translated;
  }
}

const ATTRS_TO_TRANSLATE = ["placeholder", "title", "aria-label"] as const;

function processElementAttrs(el: Element, lang: AppLanguage): void {
  if (shouldSkipElement(el)) return;
  let stored = originalAttrMap.get(el);
  if (lang === "en") {
    if (!stored) return;
    for (const attr of ATTRS_TO_TRANSLATE) {
      if (stored[attr] !== undefined && el.getAttribute(attr) !== stored[attr]) {
        el.setAttribute(attr, stored[attr]);
      }
    }
    return;
  }

  for (const attr of ATTRS_TO_TRANSLATE) {
    const val = el.getAttribute(attr);
    if (!val) continue;
    if (!stored) {
      stored = {};
      originalAttrMap.set(el, stored);
    }
    if (stored[attr] === undefined) {
      stored[attr] = val;
    }
    const translated = translateStringToAr(stored[attr]);
    if (translated && el.getAttribute(attr) !== translated) {
      el.setAttribute(attr, translated);
    }
  }
}

export function applyDomTranslation(root: Element, lang: AppLanguage): void {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  let node: Node | null = walker.currentNode;
  while (node) {
    if (node.nodeType === Node.TEXT_NODE) {
      processTextNode(node as Text, lang);
    } else if (node.nodeType === Node.ELEMENT_NODE) {
      processElementAttrs(node as Element, lang);
    }
    node = walker.nextNode();
  }
}

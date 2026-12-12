export type AppLanguage = "en" | "ar";

const LANG_STORAGE_KEY = "sl_app_lang";

export function loadPersistedLanguage(): AppLanguage {
  if (typeof window === "undefined") return "en";
  try {
    const saved = window.localStorage.getItem(LANG_STORAGE_KEY);
    return saved === "ar" ? "ar" : "en";
  } catch {
    return "en";
  }
}

export function savePersistedLanguage(lang: AppLanguage): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(LANG_STORAGE_KEY, lang);
  } catch {
    // ignore storage errors
  }
}

export function tr(lang: AppLanguage, en: string, ar: string): string {
  return lang === "ar" ? ar : en;
}

export const NAV_AR_LABELS: Record<string, string> = {
  "/": "نظرة عامة",
  "/revenue": "الإيرادات",
  "/expenses": "المصروفات",
  "/cash-flow": "التدفق النقدي",
  "/budget-vs-actual": "الميزانية مقابل الفعلي",
  "/transactions": "المعاملات",
  "/data-sources": "مصادر البيانات",
  "/reports": "التقارير",
  "/cfo-agent": "وكيل المدير المالي",
  "/settings": "الإعدادات",
};

export const BREADCRUMB_AR_LABELS: Record<string, string> = {
  Overview: "نظرة عامة",
  Revenue: "الإيرادات",
  Expenses: "المصروفات",
  "Cash Flow": "التدفق النقدي",
  "Budget vs Actual": "الميزانية مقابل الفعلي",
  Transactions: "المعاملات",
  "Data Sources": "مصادر البيانات",
  Reports: "التقارير",
  "CFO Agent": "وكيل المدير المالي",
  Settings: "الإعدادات",
};

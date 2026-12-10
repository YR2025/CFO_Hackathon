export interface DateRange {
  startDate: string;
  endDate: string;
  preset: string;
}

export const DATE_RANGE_STORAGE_KEY = "sl_date_range";

export const DEFAULT_DATE_RANGE: DateRange = {
  startDate: "2026-01-01",
  endDate: "2026-12-31",
  preset: "fy2026",
};

export const BREADCRUMB_MAP: Record<string, string> = {
  "/": "Overview",
  "/revenue": "Revenue",
  "/expenses": "Expenses",
  "/cash-flow": "Cash Flow",
  "/budget-vs-actual": "Budget vs Actual",
  "/transactions": "Transactions",
  "/data-sources": "Data Sources",
  "/reports": "Reports",
  "/cfo-agent": "CFO Agent",
  "/settings": "Settings",
};

export function getBreadcrumbLabel(pathname: string): string {
  const normalized =
    pathname.length > 1 && pathname.endsWith("/") ? pathname.slice(0, -1) : pathname;
  return BREADCRUMB_MAP[normalized] || "Dashboard";
}

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export function isValidIsoDate(value: string): boolean {
  if (!value || !ISO_DATE_RE.test(value)) return false;
  const [y, m, d] = value.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return (
    dt.getUTCFullYear() === y &&
    dt.getUTCMonth() === m - 1 &&
    dt.getUTCDate() === d
  );
}

export function validateCustomDateRange(startDate: string, endDate: string): string | null {
  if (!startDate || !endDate) {
    return "Both start date and end date are required.";
  }
  if (!isValidIsoDate(startDate) || !isValidIsoDate(endDate)) {
    return "Please enter valid dates in YYYY-MM-DD format.";
  }
  if (startDate > endDate) {
    return "Start date must be on or before end date.";
  }
  return null;
}

export function areDateRangesEqual(a: DateRange, b: DateRange): boolean {
  return a.startDate === b.startDate && a.endDate === b.endDate && a.preset === b.preset;
}

export function loadPersistedDateRange(
  storage?: Pick<Storage, "getItem"> | null
): DateRange {
  try {
    const store = storage ?? (typeof localStorage !== "undefined" ? localStorage : null);
    const raw = store?.getItem(DATE_RANGE_STORAGE_KEY);
    if (!raw) return DEFAULT_DATE_RANGE;
    const parsed = JSON.parse(raw) as Partial<DateRange>;
    if (
      typeof parsed.startDate === "string" &&
      typeof parsed.endDate === "string" &&
      validateCustomDateRange(parsed.startDate, parsed.endDate) === null
    ) {
      return {
        startDate: parsed.startDate,
        endDate: parsed.endDate,
        preset: typeof parsed.preset === "string" && parsed.preset ? parsed.preset : "custom",
      };
    }
  } catch {
    // Ignore corrupt localStorage payload and fall back safely
  }
  return DEFAULT_DATE_RANGE;
}

export function savePersistedDateRange(
  range: DateRange,
  storage?: Pick<Storage, "setItem"> | null
): void {
  if (validateCustomDateRange(range.startDate, range.endDate) !== null) return;
  try {
    const store = storage ?? (typeof localStorage !== "undefined" ? localStorage : null);
    store?.setItem(DATE_RANGE_STORAGE_KEY, JSON.stringify(range));
  } catch {
    // Ignore storage quota / privacy mode failures
  }
}

export interface DraftDateRangeState {
  startDate: string;
  endDate: string;
  error: string | null;
}

export function createDraftDateRange(applied: DateRange): DraftDateRangeState {
  return {
    startDate: applied.startDate,
    endDate: applied.endDate,
    error: null,
  };
}

export function applyDraftDateRange(
  draft: DraftDateRangeState,
  applied: DateRange
): { ok: true; next: DateRange; changed: boolean } | { ok: false; error: string } {
  const err = validateCustomDateRange(draft.startDate, draft.endDate);
  if (err) {
    return { ok: false, error: err };
  }
  const next: DateRange = {
    startDate: draft.startDate,
    endDate: draft.endDate,
    preset:
      draft.startDate === applied.startDate && draft.endDate === applied.endDate
        ? applied.preset
        : "custom",
  };
  return {
    ok: true,
    next,
    changed: !areDateRangesEqual(next, applied),
  };
}

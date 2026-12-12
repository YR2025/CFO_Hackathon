import React, { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  Bell,
  Building2,
  Calendar,
  ChevronDown,
  Globe,
  LogOut,
  Menu,
  Search,
  Settings,
  User as UserIcon,
} from "lucide-react";
import { DATE_PRESETS, useApp } from "../../context/AppContext";
import { useAuth } from "../../context/AuthContext";
import {
  applyDraftDateRange,
  createDraftDateRange,
  getBreadcrumbLabel,
  type DraftDateRangeState,
} from "../../lib/dateRange";
import { formatDateTime } from "../../lib/format";
import { BREADCRUMB_AR_LABELS, tr } from "../../lib/i18n";
import { Badge } from "../ui/Badge";

const SUPPORTED_CURRENCIES = ["EGP", "USD", "EUR", "GBP", "SAR", "AED"];

export const TopBar: React.FC = () => {
  const { user, logout } = useAuth();
  const {
    companies,
    activeCompany,
    selectCompany,
    dateRange,
    setDateRange,
    currency,
    setCurrency,
    language,
    toggleLanguage,
    setMobileNavOpen,
    notifications,
  } = useApp();

  const navigate = useNavigate();
  const location = useLocation();

  const [searchQuery, setSearchQuery] = useState("");
  const [showDateMenu, setShowDateMenu] = useState(false);
  const [draftRange, setDraftRange] = useState<DraftDateRangeState>(() =>
    createDraftDateRange(dateRange)
  );
  const [showNotif, setShowNotif] = useState(false);
  const [showProfile, setShowProfile] = useState(false);

  useEffect(() => {
    setDraftRange(createDraftDateRange(dateRange));
  }, [dateRange]);

  const rawPageLabel = getBreadcrumbLabel(location.pathname);
  const pageLabel = language === "ar" ? BREADCRUMB_AR_LABELS[rawPageLabel] || rawPageLabel : rawPageLabel;

  const handleToggleDateMenu = () => {
    setShowDateMenu((open) => {
      const next = !open;
      if (next) {
        setDraftRange(createDraftDateRange(dateRange));
      }
      return next;
    });
    setShowNotif(false);
    setShowProfile(false);
  };

  const handleApplyCustomRange = () => {
    const outcome = applyDraftDateRange(draftRange, dateRange);
    if (!outcome.ok) {
      setDraftRange((prev) => ({ ...prev, error: outcome.error }));
      return;
    }
    if (outcome.changed) {
      setDateRange(outcome.next);
    }
    setShowDateMenu(false);
  };

  const handleGlobalSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const q = searchQuery.trim();
    if (!q) return;
    navigate(`/transactions?search=${encodeURIComponent(q)}`);
  };

  const errorNotifCount = notifications.filter(
    (n) => n.status === "failed" || n.status === "rolled_back" || n.rows_rejected > 0
  ).length;

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white">
      <div className="flex h-16 items-center justify-between gap-3 px-4 lg:px-6">
        {/* Left: Mobile Menu + Breadcrumbs + Company Selector */}
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={() => setMobileNavOpen(true)}
            aria-label="Open navigation menu"
            className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 md:hidden"
          >
            <Menu className="h-5 w-5" />
          </button>

          <div className="hidden xl:flex items-center gap-1.5 text-xs text-slate-500">
            <span className="font-medium text-slate-400">SmartLedger</span>
            <span>/</span>
            <span className="font-semibold text-slate-800">{pageLabel}</span>
          </div>

          {/* Company selector */}
          <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5">
            <Building2 className="h-4 w-4 text-slate-500 shrink-0" />
            <select
              aria-label="Select company"
              value={activeCompany?.id || ""}
              onChange={(e) => selectCompany(e.target.value)}
              className="max-w-[180px] sm:max-w-[220px] truncate bg-transparent text-xs font-semibold text-slate-800 focus:outline-none"
            >
              {companies.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} {c.is_demo ? "(DEMO)" : "(LIVE)"}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Center: Global Search */}
        <form onSubmit={handleGlobalSearch} className="hidden lg:flex flex-1 max-w-sm">
          <div className="relative w-full">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={tr(language, "Search transactions, invoices, customers, vendors...", "ابحث في المعاملات، الفواتير، العملاء، الموردين...")}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-9 pr-3 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-blue-500/20"
            />
          </div>
        </form>

        {/* Right: Date Range + Currency + Notifications + Profile */}
        <div className="flex items-center gap-2">
          {/* Date Range Popover */}
          <div className="relative">
            <button
              type="button"
              onClick={handleToggleDateMenu}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Calendar className="h-3.5 w-3.5 text-slate-500" />
              <span className="hidden sm:inline tabular-nums">
                {dateRange.startDate} → {dateRange.endDate}
              </span>
              <span className="sm:hidden">{tr(language, "Period", "الفترة")}</span>
              <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
            </button>

            {showDateMenu && (
              <div className="absolute right-0 mt-2 w-72 rounded-xl border border-slate-200 bg-white p-4 shadow-xl z-40">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  {tr(language, "Reporting Period", "فترة التقرير")}
                </div>
                <div className="mt-2 grid grid-cols-1 gap-1">
                  {DATE_PRESETS.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => {
                        setDateRange({ startDate: p.start, endDate: p.end, preset: p.id });
                        setShowDateMenu(false);
                      }}
                      className={`rounded-lg px-2.5 py-1.5 text-left text-xs font-medium ${
                        dateRange.preset === p.id
                          ? "bg-blue-50 text-blue-700"
                          : "text-slate-700 hover:bg-slate-100"
                      }`}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
                <div className="mt-3 border-t border-slate-100 pt-3 space-y-2">
                  <div className="text-[11px] font-semibold text-slate-500">{tr(language, "Custom Range", "فترة مخصصة")}</div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="text-[10px] text-slate-500">{tr(language, "Start", "من")}</label>
                      <input
                        type="date"
                        aria-label="Custom start date"
                        value={draftRange.startDate}
                        onChange={(e) =>
                          setDraftRange((prev) => ({
                            ...prev,
                            startDate: e.target.value,
                            error: null,
                          }))
                        }
                        className="mt-0.5 w-full rounded border border-slate-200 px-2 py-1 text-xs"
                      />
                    </div>
                    <div>
                      <label className="text-[10px] text-slate-500">{tr(language, "End", "إلى")}</label>
                      <input
                        type="date"
                        aria-label="Custom end date"
                        value={draftRange.endDate}
                        onChange={(e) =>
                          setDraftRange((prev) => ({
                            ...prev,
                            endDate: e.target.value,
                            error: null,
                          }))
                        }
                        className="mt-0.5 w-full rounded border border-slate-200 px-2 py-1 text-xs"
                      />
                    </div>
                  </div>
                  {draftRange.error && (
                    <div role="alert" className="rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] text-rose-700">
                      {draftRange.error}
                    </div>
                  )}
                  <button
                    type="button"
                    onClick={handleApplyCustomRange}
                    className="w-full rounded-lg bg-navy-900 py-1.5 text-xs font-medium text-white hover:bg-navy-800"
                  >
                    {tr(language, "Apply Range", "تطبيق الفترة")}
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Language toggle (EN / عربي) */}
          <button
            type="button"
            onClick={toggleLanguage}
            aria-label={tr(language, "Switch to Arabic", "التبديل إلى الإنجليزية")}
            title={tr(language, "Switch UI to Arabic (RTL)", "تحويل الواجهة إلى الإنجليزية (LTR)")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Globe className="h-3.5 w-3.5 text-blue-600" />
            <span>{language === "ar" ? "EN" : "عربي"}</span>
          </button>

          {/* Currency selector */}
          <select
            aria-label="Select reporting currency"
            value={currency}
            onChange={(e) => setCurrency(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-mono text-xs font-semibold text-slate-700 hover:bg-slate-50 focus:border-blue-500 focus:outline-none"
          >
            {SUPPORTED_CURRENCIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          {/* Notifications */}
          <div className="relative">
            <button
              type="button"
              onClick={() => {
                setShowNotif((s) => !s);
                setShowDateMenu(false);
                setShowProfile(false);
              }}
              aria-label="Notifications"
              className="relative rounded-lg p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-700"
            >
              <Bell className="h-4.5 w-4.5" />
              {errorNotifCount > 0 && (
                <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-rose-600" />
              )}
            </button>

            {showNotif && (
              <div className="absolute right-0 mt-2 w-80 rounded-xl border border-slate-200 bg-white p-3 shadow-xl z-40">
                <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                  <span className="text-xs font-semibold text-slate-800">{tr(language, "Ingestion & Sync Activity", "نشاط الاستيراد والمزامنة")}</span>
                  <button
                    type="button"
                    onClick={() => {
                      setShowNotif(false);
                      navigate("/data-sources");
                    }}
                    className="text-[11px] font-medium text-blue-600 hover:underline"
                  >
                    {tr(language, "View all", "عرض الكل")}
                  </button>
                </div>
                <div className="mt-2 max-h-64 space-y-2 overflow-y-auto">
                  {notifications.length === 0 ? (
                    <p className="py-6 text-center text-xs text-slate-400">{tr(language, "No recent sync events.", "لا توجد عمليات مزامنة حديثة.")}</p>
                  ) : (
                    notifications.map((job) => (
                      <div key={job.id} className="rounded-lg border border-slate-100 bg-slate-50 p-2.5 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-slate-800 truncate">
                            {job.data_source_name || job.original_filename || "Import Job"}
                          </span>
                          <Badge
                            variant={
                              job.status === "completed"
                                ? "success"
                                : job.status === "completed_with_errors"
                                  ? "warning"
                                  : job.status === "failed" || job.status === "rolled_back"
                                    ? "danger"
                                    : "neutral"
                            }
                          >
                            {job.status}
                          </Badge>
                        </div>
                        <div className="mt-1 text-[11px] text-slate-500">
                          {job.rows_imported} imported · {job.rows_rejected} rejected ·{" "}
                          {formatDateTime(job.completed_at || job.created_at)}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Profile Menu */}
          <div className="relative">
            <button
              type="button"
              onClick={() => {
                setShowProfile((s) => !s);
                setShowDateMenu(false);
                setShowNotif(false);
              }}
              className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <div className="flex h-6 w-6 items-center justify-center rounded-full bg-navy-900 text-[11px] font-semibold text-white">
                {user?.full_name
                  ?.split(" ")
                  .map((p) => p[0])
                  .slice(0, 2)
                  .join("")
                  .toUpperCase() || "U"}
              </div>
              <span className="hidden md:inline max-w-[110px] truncate">{user?.full_name}</span>
              <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
            </button>

            {showProfile && (
              <div className="absolute right-0 mt-2 w-56 rounded-xl border border-slate-200 bg-white p-2 shadow-xl z-40">
                <div className="border-b border-slate-100 px-3 py-2">
                  <div className="text-xs font-semibold text-slate-900">{user?.full_name}</div>
                  <div className="truncate text-[11px] text-slate-500">{user?.email}</div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setShowProfile(false);
                    navigate("/settings");
                  }}
                  className="mt-1 flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs text-slate-700 hover:bg-slate-100"
                >
                  <Settings className="h-3.5 w-3.5" />
                  {tr(language, "Company & User Settings", "إعدادات الشركة والمستخدم")}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setShowProfile(false);
                    logout();
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs text-rose-600 hover:bg-rose-50"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  {tr(language, "Sign out", "تسجيل الخروج")}
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
};

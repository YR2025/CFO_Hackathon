import React from "react";
import { NavLink } from "react-router-dom";
import {
  ArrowLeftRight,
  BarChart3,
  Bot,
  Building2,
  ChevronLeft,
  ChevronRight,
  Database,
  FileBarChart2,
  LayoutDashboard,
  Scale,
  Settings,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";
import { useApp } from "../../context/AppContext";
import { NAV_AR_LABELS, tr } from "../../lib/i18n";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/revenue", label: "Revenue", icon: TrendingUp },
  { to: "/expenses", label: "Expenses", icon: TrendingDown },
  { to: "/cash-flow", label: "Cash Flow", icon: ArrowLeftRight },
  { to: "/budget-vs-actual", label: "Budget vs Actual", icon: Scale },
  { to: "/transactions", label: "Transactions", icon: BarChart3 },
  { to: "/data-sources", label: "Data Sources", icon: Database },
  { to: "/reports", label: "Reports", icon: FileBarChart2 },
  { to: "/cfo-agent", label: "CFO Agent", icon: Bot },
  { to: "/settings", label: "Settings", icon: Settings },
];

export const Sidebar: React.FC = () => {
  const { sidebarCollapsed, setSidebarCollapsed, mobileNavOpen, setMobileNavOpen, activeCompany, language } =
    useApp();

  const renderLinks = (collapsed: boolean) => (
    <nav className="flex-1 space-y-1 px-2.5 py-4" aria-label="Main navigation">
      {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => {
        const displayLabel = language === "ar" ? NAV_AR_LABELS[to] || label : label;
        return (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={() => setMobileNavOpen(false)}
            title={collapsed ? displayLabel : undefined}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                isActive
                  ? "bg-blue-600 text-white shadow-sm"
                  : "text-slate-300 hover:bg-slate-800/80 hover:text-white"
              } ${collapsed ? "justify-center px-2" : ""}`
            }
          >
            <Icon className="h-4.5 w-4.5 shrink-0" />
            {!collapsed && <span className="truncate">{displayLabel}</span>}
          </NavLink>
        );
      })}
    </nav>
  );

  return (
    <>
      {/* Desktop sidebar */}
      <aside
        className={`hidden md:flex md:flex-col md:shrink-0 bg-navy-900 text-slate-100 border-e border-slate-800 transition-all duration-200 ${
          sidebarCollapsed ? "w-[72px]" : "w-64"
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-800 px-4">
          <div className="flex items-center gap-2.5 overflow-hidden">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-blue-600 text-white font-bold text-sm">
              SL
            </div>
            {!sidebarCollapsed && (
              <div className="truncate">
                <div className="text-sm font-bold tracking-tight text-white">SmartLedger</div>
                <div className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
                  {tr(language, "Financial Intelligence", "الذكاء المالي")}
                </div>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            {sidebarCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        {renderLinks(sidebarCollapsed)}

        {!sidebarCollapsed && activeCompany && (
          <div className="border-t border-slate-800 p-3.5">
            <div className="flex items-center gap-2.5 rounded-lg bg-slate-800/70 px-3 py-2.5">
              <Building2 className="h-4 w-4 shrink-0 text-blue-400" />
              <div className="min-w-0 flex-1">
                <div className="truncate text-xs font-semibold text-white">{activeCompany.name}</div>
                <div className="text-[11px] text-slate-400">
                  {tr(language, "Base:", "العملة:")} {activeCompany.base_currency} ·{" "}
                  {activeCompany.is_demo ? tr(language, "Demo Mode", "وضع التجربة") : tr(language, "Live Tenant", "شركة فعلية")}
                </div>
              </div>
            </div>
          </div>
        )}
      </aside>

      {/* Mobile drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div className="fixed inset-0 bg-slate-950/60" onClick={() => setMobileNavOpen(false)} />
          <aside className="relative z-10 flex w-64 flex-col bg-navy-900 text-slate-100 shadow-2xl">
            <div className="flex h-16 items-center justify-between border-b border-slate-800 px-4">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 text-white font-bold text-sm">
                  SL
                </div>
                <span className="text-sm font-bold text-white">SmartLedger</span>
              </div>
              <button
                type="button"
                onClick={() => setMobileNavOpen(false)}
                aria-label="Close navigation"
                className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {renderLinks(false)}
          </aside>
        </div>
      )}
    </>
  );
};

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, setApiCompanyId } from "../lib/api";
import type { Company, ImportJob } from "../types/api";
import { useAuth } from "./AuthContext";

export interface DateRange {
  startDate: string;
  endDate: string;
  preset: string;
}

interface AppContextValue {
  companies: Company[];
  activeCompany: Company | null;
  companiesLoading: boolean;
  selectCompany: (companyId: string) => void;
  refreshCompanies: () => Promise<void>;

  dateRange: DateRange;
  setDateRange: (range: DateRange) => void;

  currency: string;
  setCurrency: (currency: string) => void;

  sidebarCollapsed: boolean;
  setSidebarCollapsed: (v: boolean) => void;
  mobileNavOpen: boolean;
  setMobileNavOpen: (v: boolean) => void;

  notifications: ImportJob[];
  refreshNotifications: () => Promise<void>;
  dataVersion: number;
  bumpDataVersion: () => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export const DATE_PRESETS: Array<{ id: string; label: string; start: string; end: string }> = [
  { id: "fy2026", label: "FY 2026 (Full Year)", start: "2026-01-01", end: "2026-12-31" },
  { id: "q4_2026", label: "Q4 2026", start: "2026-10-01", end: "2026-12-31" },
  { id: "q3_2026", label: "Q3 2026", start: "2026-07-01", end: "2026-09-30" },
  { id: "h2_2026", label: "H2 2026", start: "2026-07-01", end: "2026-12-31" },
  { id: "h1_2026", label: "H1 2026", start: "2026-01-01", end: "2026-06-30" },
];

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useAuth();
  const [companies, setCompanies] = useState<Company[]>([]);
  const [activeCompany, setActiveCompany] = useState<Company | null>(null);
  const [companiesLoading, setCompaniesLoading] = useState(false);

  const [dateRange, setDateRange] = useState<DateRange>({
    startDate: "2026-01-01",
    endDate: "2026-12-31",
    preset: "fy2026",
  });
  const [currency, setCurrency] = useState<string>("EGP");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [notifications, setNotifications] = useState<ImportJob[]>([]);
  const [dataVersion, setDataVersion] = useState(0);

  const bumpDataVersion = useCallback(() => {
    setDataVersion((v) => v + 1);
  }, []);

  const refreshCompanies = useCallback(async () => {
    if (!user) {
      setCompanies([]);
      setActiveCompany(null);
      return;
    }
    setCompaniesLoading(true);
    try {
      const list = await api.listCompanies();
      setCompanies(list);
      const savedId = localStorage.getItem("sl_company_id");
      // Prefer saved company; otherwise default to demo company if present so first login is informative, else first company
      let chosen = list.find((c) => c.id === savedId);
      if (!chosen) {
        chosen = list.find((c) => c.is_demo) || list[0] || null;
      }
      if (chosen) {
        setApiCompanyId(chosen.id);
        setActiveCompany(chosen);
        setCurrency(chosen.base_currency);
      } else {
        setApiCompanyId(null);
        setActiveCompany(null);
      }
    } finally {
      setCompaniesLoading(false);
    }
  }, [user]);

  useEffect(() => {
    refreshCompanies();
  }, [refreshCompanies]);

  const refreshNotifications = useCallback(async () => {
    if (!user || !activeCompany) {
      setNotifications([]);
      return;
    }
    try {
      const jobs = await api.listImportJobs();
      setNotifications(jobs.slice(0, 8));
    } catch {
      setNotifications([]);
    }
  }, [user, activeCompany]);

  useEffect(() => {
    refreshNotifications();
  }, [refreshNotifications, dataVersion]);

  const selectCompany = (companyId: string) => {
    const found = companies.find((c) => c.id === companyId);
    if (!found) return;
    setApiCompanyId(found.id);
    setActiveCompany(found);
    setCurrency(found.base_currency);
    bumpDataVersion();
  };

  return (
    <AppContext.Provider
      value={{
        companies,
        activeCompany,
        companiesLoading,
        selectCompany,
        refreshCompanies,
        dateRange,
        setDateRange,
        currency,
        setCurrency,
        sidebarCollapsed,
        setSidebarCollapsed,
        mobileNavOpen,
        setMobileNavOpen,
        notifications,
        refreshNotifications,
        dataVersion,
        bumpDataVersion,
      }}
    >
      {children}
    </AppContext.Provider>
  );
};

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used inside AppProvider");
  return ctx;
}

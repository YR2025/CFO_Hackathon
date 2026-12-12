import React from "react";
import { AlertCircle, ArrowRight } from "lucide-react";
import { useApp } from "../../context/AppContext";
import { tr } from "../../lib/i18n";

export const DemoBanner: React.FC = () => {
  const { activeCompany, companies, selectCompany, language } = useApp();

  if (!activeCompany?.is_demo) return null;

  const liveCompany = companies.find((c) => !c.is_demo);

  return (
    <div className="border-b border-amber-200 bg-amber-50 px-4 py-2 lg:px-6">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-amber-900">
        <div className="flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0 text-amber-700" />
          <span>
            {language === "ar" ? (
              <>
                <strong className="font-semibold">وضع التجربة (DEMO):</strong> أنت تعرض حالياً بيانات{" "}
                <span className="font-semibold">{activeCompany.name}</span> التجريبية. جميع الحسابات حتمية ومعزولة عن شركاتك الفعلية.
              </>
            ) : (
              <>
                <strong className="font-semibold">DEMO MODE:</strong> You are viewing the explicit{" "}
                <span className="font-semibold">{activeCompany.name}</span> demo dataset. All calculations are
                deterministic and isolated from live imported companies.
              </>
            )}
          </span>
        </div>
        {liveCompany && (
          <button
            type="button"
            onClick={() => selectCompany(liveCompany.id)}
            className="inline-flex items-center gap-1 rounded-md border border-amber-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-amber-900 hover:bg-amber-100"
          >
            {tr(language, `Switch to Live Tenant (${liveCompany.name})`, `التبديل للشركة الفعلية (${liveCompany.name})`)}
            <ArrowRight className="h-3 w-3" />
          </button>
        )}
      </div>
    </div>
  );
};

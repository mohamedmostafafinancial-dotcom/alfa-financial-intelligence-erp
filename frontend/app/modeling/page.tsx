"use client";
import { useEffect, useState } from "react";
import Shell from "../../lib/Shell";
import { apiGet } from "../../lib/api";
import { headers, API } from "../../lib/api";
import { tr } from "../../lib/i18n";

const LABELS: Record<string, { en: string; ar: string }> = {
  revenue_growth: { en: "Revenue growth", ar: "نمو الإيرادات" },
  revenue_growth_step: { en: "Growth step / year", ar: "تغير النمو سنوياً" },
  cogs_pct: { en: "COGS % of revenue", ar: "نسبة التكلفة" },
  opex_pct: { en: "Opex % of revenue", ar: "نسبة المصروفات" },
  dep_rate: { en: "Depreciation rate", ar: "معدل الإهلاك" },
  capex_pct: { en: "Capex % of revenue", ar: "نسبة الإنفاق الرأسمالي" },
  dso: { en: "DSO (days)", ar: "فترة التحصيل (يوم)" },
  dio: { en: "DIO (days)", ar: "فترة المخزون (يوم)" },
  dpo: { en: "DPO (days)", ar: "فترة السداد (يوم)" },
  interest_rate: { en: "Interest rate", ar: "سعر الفائدة" },
  cash_rate: { en: "Cash yield", ar: "عائد النقدية" },
  tax_rate: { en: "Tax rate", ar: "معدل الضريبة" },
  payout: { en: "Dividend payout", ar: "نسبة التوزيع" },
  debt_repayment: { en: "Debt repayment / year", ar: "سداد الدين سنوياً" },
};
const MONEY = (v: number) => (v == null ? "-" : `${(v / 1e6).toFixed(2)}M`);

export default function Modeling() {
  const [assum, setAssum] = useState<Record<string, any>>({});
  const [editable, setEditable] = useState(false);
  const [out, setOut] = useState<any>(null);
  const [saved, setSaved] = useState("");
  useEffect(() => {
    apiGet("/p2/modeling/assumptions").then((r) => { setAssum(r.values); setEditable(r.editable); }).catch(() => {});
    apiGet("/p2/modeling/run").then(setOut).catch(() => {});
  }, []);
  const save = async () => {
    const r = await fetch(`${API}/p2/modeling/assumptions`, {
      method: "PUT", headers: { "Content-Type": "application/json", ...headers() },
      body: JSON.stringify({ model: "three_statement", values: assum }),
    });
    if (r.ok) {
      setSaved("saved");
      apiGet("/p2/modeling/run").then(setOut).catch(() => {});
      setTimeout(() => setSaved(""), 2000);
    }
  };
  return (
    <Shell>
      {(lang) => (
        <div className="space-y-4">
          <div className="bg-white rounded-lg shadow p-4">
            <h1 className="font-bold text-navy mb-3">{tr("assumptions", lang)}</h1>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {Object.keys(LABELS).map((k) => (
                <label key={k} className="text-xs">
                  <span className="block text-gray-500">{lang === "ar" ? LABELS[k].ar : LABELS[k].en}</span>
                  <input className="border rounded w-full p-1" type="number" step="any" placeholder="auto"
                         value={assum[k] ?? ""} disabled={!editable}
                         onChange={(e) => setAssum({ ...assum, [k]: parseFloat(e.target.value) })} />
                </label>
              ))}
            </div>
            {editable && (
              <button onClick={save} className="mt-3 bg-navy text-white text-sm px-4 py-1 rounded">
                {tr("save", lang)}{saved ? " ✓" : ""}
              </button>
            )}
          </div>
          {out && (
            <div className="bg-white rounded-lg shadow p-4 overflow-x-auto">
              <h1 className="font-bold text-navy mb-2">{lang === "ar" ? "الإسقاط والتقييم" : "Projection & DCF"}</h1>
              <div className="text-xs text-gray-600 mb-2">
                WACC {(out.wacc.wacc * 100).toFixed(2)}% | EV {MONEY(out.dcf.enterprise_value)} SAR |{" "}
                {lang === "ar" ? "قيمة الملكية" : "Equity"} {MONEY(out.dcf.equity_value)} SAR
              </div>
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-navy text-white">
                    {["Year", "Revenue", "EBITDA", "Net income", "CFO", "CFI", "CFF"].map((c) => (
                      <th key={c} className="px-2 py-1 text-xs">{c}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {out.projection.map((r: any) => (
                    <tr key={r.year} className="border-b">
                      <td className="px-2 py-1 text-xs font-bold">{r.year}</td>
                      <td className="px-2 py-1 text-xs">{MONEY(r.revenue)}</td>
                      <td className="px-2 py-1 text-xs">{MONEY(r.ebitda)}</td>
                      <td className="px-2 py-1 text-xs">{MONEY(r.net_income)}</td>
                      <td className="px-2 py-1 text-xs">{MONEY(r.cfo)}</td>
                      <td className="px-2 py-1 text-xs">{MONEY(r.cfi)}</td>
                      <td className="px-2 py-1 text-xs">{MONEY(r.cff)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </Shell>
  );
}

"use client";
import { useEffect, useState } from "react";
import Shell from "../lib/Shell";
import { apiGet } from "../lib/api";
import { fmtMoney } from "../lib/format";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";

export default function Dashboard() {
  const [kpis, setKpis] = useState<any[]>([]);
  const [trend, setTrend] = useState<any>(null);
  useEffect(() => {
    apiGet("/kpis").then(setKpis).catch(() => {});
    apiGet("/reports/monthly-trend").then(setTrend).catch(() => {});
  }, []);
  const data = trend
    ? trend.rows.map((r: any[]) => ({ month: r[0], revenue: r[1], direct: r[2], opex: r[3], ebitda: r[4] }))
    : [];
  return (
    <Shell>
      {(lang) => (
        <div>
          <h1 className="text-xl font-bold text-navy mb-4">{lang === "ar" ? "لوحة مؤشرات الأداء - السنة المالية 2025" : "KPI Dashboard - FY2025"}</h1>
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 mb-6">
            {kpis.slice(0, 18).map((k) => (
              <div key={k.key} className="bg-white rounded-lg shadow p-3 border-r-4 border-gold">
                <div className="text-xs text-gray-500">{lang === "ar" ? k.name_ar : k.name_en}</div>
                <div className="text-lg font-bold text-navy">
                  {k.unit === "%" ? `${k.value}%` : k.unit === "x" || k.unit === "days" ? k.value : fmtMoney(k.value, lang)}
                </div>
                <div className={`text-xs ${k.indicator === "up" ? "text-green-600" : k.indicator === "down" ? "text-red-500" : "text-gray-400"}`}>
                  {k.indicator === "up" ? "▲" : k.indicator === "down" ? "▼" : "●"} {k.variance_pct != null ? `${k.variance_pct}%` : ""}
                </div>
                <div className="text-[10px] text-gray-400 mt-1">{k.formula}</div>
              </div>
            ))}
          </div>
          <div className="bg-white rounded-lg shadow p-4">
            <h2 className="font-bold text-navy mb-2">{lang === "ar" ? "الاتجاه الشهري" : "Monthly trend"}</h2>
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={data}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="month" fontSize={10} />
                <YAxis fontSize={10} tickFormatter={(v) => `${(v / 1e6).toFixed(1)}M`} />
                <Tooltip formatter={(v: any) => fmtMoney(Number(v), lang)} />
                <Bar dataKey="revenue" fill="#1F3864" name={lang === "ar" ? "الإيراد" : "Revenue"} />
                <Bar dataKey="ebitda" fill="#BF9000" name="EBITDA" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </Shell>
  );
}

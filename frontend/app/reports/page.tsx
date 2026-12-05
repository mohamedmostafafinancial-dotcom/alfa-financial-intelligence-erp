"use client";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Shell from "../../lib/Shell";
import { apiGet, API, headers } from "../../lib/api";
import { fmtValue } from "../../lib/format";
import { tr } from "../../lib/i18n";

function ReportsInner() {
  const params = useSearchParams();
  const [list, setList] = useState<any[]>([]);
  const [report, setReport] = useState<any>(null);
  const [q, setQ] = useState("");
  const [key, setKey] = useState(params.get("key") || "income-statement");
  useEffect(() => { apiGet("/reports").then(setList).catch(() => {}); }, []);
  useEffect(() => { if (key) apiGet(`/reports/${key}`).then(setReport).catch(() => setReport(null)); }, [key]);
  return (
    <Shell>
      {(lang) => (
        <div className="flex gap-4">
          <aside className="w-64 shrink-0">
            <input className="border rounded w-full p-2 mb-2 text-sm" placeholder={tr("search", lang)}
                   value={q} onChange={(e) => setQ(e.target.value)} />
            <div className="bg-white rounded-lg shadow max-h-[70vh] overflow-y-auto">
              {list.filter((r) => (r.title_en + r.title_ar).toLowerCase().includes(q.toLowerCase())).map((r) => (
                <button key={r.key} onClick={() => setKey(r.key)}
                        className={`block w-full text-start px-3 py-2 text-sm border-b ${key === r.key ? "bg-sand font-bold text-navy" : ""}`}>
                  <div>{lang === "ar" ? r.title_ar : r.title_en}</div>
                  <div className="text-[10px] text-gray-400">{r.group}</div>
                </button>
              ))}
            </div>
          </aside>
          <section className="flex-1">
            {report && (
              <div className="bg-white rounded-lg shadow p-4">
                <div className="flex items-center justify-between mb-3">
                  <h1 className="font-bold text-navy">{lang === "ar" ? report.title_ar : report.title_en}</h1>
                  <div className="flex gap-2">
                    <a className="bg-navy text-white text-xs px-3 py-1 rounded" href={`${API}/reports/${key}/export.xlsx`} onClick={(e) => {
                      e.preventDefault();
                      fetch(`${API}/reports/${key}/export.xlsx`, { headers: headers() }).then((r) => r.blob()).then((b) => {
                        const a = document.createElement("a");
                        a.href = URL.createObjectURL(b); a.download = `${key}-FY2025.xlsx`; a.click();
                      });
                    }}>{tr("exportExcel", lang)}</a>
                    <a className="bg-gold text-white text-xs px-3 py-1 rounded" href="#" onClick={(e) => {
                      e.preventDefault();
                      fetch(`${API}/reports/${key}/export.pdf?lang=${lang}`, { headers: headers() }).then((r) => r.blob()).then((b) => {
                        const a = document.createElement("a");
                        a.href = URL.createObjectURL(b); a.download = `${key}-FY2025.pdf`; a.click();
                      });
                    }}>{tr("exportPdf", lang)}</a>
                  </div>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-navy text-white">
                        {report.columns.map((c: any) => (
                          <th key={c.key} className="px-2 py-1 text-xs">{lang === "ar" && c.ar ? c.ar : c.en}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {report.rows.slice(0, 400).map((row: any[], i: number) => (
                        <tr key={i} className={`${row[0] === "T" || row[0] === "S" ? "font-bold bg-sand" : i % 2 ? "bg-gray-50" : ""}`}>
                          {row.map((v: any, j: number) => (
                            <td key={j} className="px-2 py-1 border-b text-xs">
                              {fmtValue(v, report.columns[j]?.fmt || "text", lang)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {report.meta?.note && <p className="text-xs text-gray-500 mt-2">{report.meta.note}</p>}
                {report.rows.length > 400 && <p className="text-xs text-gray-400 mt-2">Showing 400 of {report.rows.length} rows - export for the full report.</p>}
              </div>
            )}
          </section>
        </div>
      )}
    </Shell>
  );
}
export default function Reports() {
  return <Suspense><ReportsInner /></Suspense>;
}

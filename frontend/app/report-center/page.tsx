"use client";
import { useEffect, useState } from "react";
import Shell from "../../lib/Shell";
import { apiGet } from "../../lib/api";
import { download } from "../../lib/ModuleWorkspace";
import { tr } from "../../lib/i18n";
import { flatten } from "../../lib/p4";

type Rep = { no: number; key: string; en: string; ar: string; source: string };

export default function ReportCenter() {
  const [list, setList] = useState<Rep[]>([]);
  const [key, setKey] = useState("");
  const [data, setData] = useState<any>(null);
  const [q, setQ] = useState("");
  useEffect(() => { apiGet("/p4/report-center").then((l) => { setList(l); if (l[0]) setKey(l[0].key); }).catch(() => {}); }, []);
  useEffect(() => { if (key) apiGet(`/p4/report-center/${key}?fmt=json`).then(setData).catch(() => setData(null)); }, [key]);
  return (
    <Shell>
      {(lang) => (
        <div className="flex gap-4">
          <aside className="w-72 shrink-0">
            <input className="border rounded w-full p-2 mb-2 text-sm" placeholder={tr("search", lang)} value={q} onChange={(e) => setQ(e.target.value)} />
            <div className="bg-white rounded shadow max-h-[70vh] overflow-y-auto">
              {list.filter((r) => (r.en + r.ar).toLowerCase().includes(q.toLowerCase())).map((r) => (
                <button key={r.key} onClick={() => setKey(r.key)} className={`block w-full text-start px-3 py-2 text-sm border-b ${key === r.key ? "bg-sand font-bold text-navy" : ""}`}>
                  {r.no}. {lang === "ar" ? r.ar : r.en}
                </button>
              ))}
            </div>
          </aside>
          <section className="flex-1 bg-white rounded shadow p-4">
            <div className="flex items-center justify-between mb-3">
              <h1 className="font-bold text-navy">{data ? (lang === "ar" ? data.title_ar : data.title_en) : tr("loading", lang)}</h1>
              <div className="flex gap-2">
                {(["xlsx", "pdf", "docx"] as const).map((f) => (
                  <button key={f} className="bg-navy text-white text-xs px-3 py-1 rounded" onClick={() => download(`/p4/report-center/${key}?fmt=${f}&lang=${lang}`, `${key}_${lang}.${f}`)}>
                    {f === "xlsx" ? "Excel" : f === "pdf" ? "PDF" : "Word"}
                  </button>
                ))}
              </div>
            </div>
            {data && (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead><tr className="bg-sand text-navy">{(data.columns || []).map((c: any) => <th key={c.key} className="p-2 text-start">{lang === "ar" ? c.ar : c.en}</th>)}</tr></thead>
                  <tbody>{(data.rows || []).map((r: any[], i: number) => <tr key={i} className="border-b">{r.map((v, j) => <td key={j} className="p-2" dir="auto">{String(v ?? "")}</td>)}</tr>)}</tbody>
                </table>
                {(data.notes || []).map((n: string, i: number) => <p key={i} className="text-[11px] text-gray-500 mt-2">{n}</p>)}
              </div>
            )}
          </section>
        </div>
      )}
    </Shell>
  );
}

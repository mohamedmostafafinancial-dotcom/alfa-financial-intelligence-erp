"use client";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Shell from "../../lib/Shell";
import { apiGet, API, headers } from "../../lib/api";
import { fmtValue } from "../../lib/format";
import { tr } from "../../lib/i18n";

const GROUPS = ["Group", "Multi-Currency", "IFRS", "Modeling", "Corporate Finance", "Contracting",
                "Catering", "Treasury", "Compliance", "Security"];
const GROUP_AR: Record<string, string> = {
  Group: "المجموعة", "Multi-Currency": "تعدد العملات", IFRS: "المعايير الدولية", Modeling: "النمذجة",
  "Corporate Finance": "التمويل المؤسسي", Contracting: "المقاولات", Catering: "الإعاشة والحج",
  Treasury: "الخزينة", Compliance: "الامتثال", Security: "الأمان",
};

function EnterpriseInner() {
  const params = useSearchParams();
  const [list, setList] = useState<any[]>([]);
  const [report, setReport] = useState<any>(null);
  const [grp, setGrp] = useState(params.get("group") || "Group");
  const [key, setKey] = useState(params.get("key") || "p2_entities");
  useEffect(() => { apiGet("/p2/reports").then(setList).catch(() => {}); }, []);
  useEffect(() => { if (key) apiGet(`/p2/reports/${key}`).then(setReport).catch(() => setReport(null)); }, [key]);
  const download = (fmt: string, lang: string) => {
    fetch(`${API}/p2/reports/${key}/export.${fmt}${fmt === "pdf" ? `?lang=${lang}` : ""}`, { headers: headers() })
      .then((r) => r.blob()).then((b) => {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(b); a.download = `${key}.${fmt}`; a.click();
      });
  };
  return (
    <Shell>
      {(lang) => (
        <div>
          <div className="flex gap-2 mb-3 overflow-x-auto">
            {GROUPS.map((g) => (
              <button key={g} onClick={() => { setGrp(g); setKey(""); setReport(null); }}
                      className={`px-3 py-1 rounded text-xs whitespace-nowrap ${grp === g ? "bg-navy text-white" : "bg-white text-navy shadow"}`}>
                {lang === "ar" ? GROUP_AR[g] : g}
              </button>
            ))}
          </div>
          <div className="flex gap-4">
            <aside className="w-64 shrink-0">
              <div className="bg-white rounded-lg shadow max-h-[70vh] overflow-y-auto">
                {list.filter((r) => r.group === grp).map((r) => (
                  <button key={r.key} onClick={() => setKey(r.key)}
                          className={`block w-full text-start px-3 py-2 text-sm border-b ${key === r.key ? "bg-sand font-bold text-navy" : ""}`}>
                    {lang === "ar" ? r.title_ar : r.title_en}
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
                      <button className="bg-navy text-white text-xs px-3 py-1 rounded" onClick={() => download("xlsx", lang)}>
                        {tr("exportExcel", lang)}
                      </button>
                      <button className="bg-gold text-white text-xs px-3 py-1 rounded" onClick={() => download("pdf", lang)}>
                        {tr("exportPdf", lang)}
                      </button>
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
                          <tr key={i} className={i % 2 ? "bg-gray-50" : ""}>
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
                  {report.meta?.note_en && (
                    <p className="text-xs text-gray-500 mt-2">{lang === "ar" ? report.meta.note_ar : report.meta.note_en}</p>
                  )}
                  {report.meta?.disclaimer && <p className="text-xs text-gray-500 mt-2">{report.meta.disclaimer}</p>}
                </div>
              )}
            </section>
          </div>
        </div>
      )}
    </Shell>
  );
}
export default function Enterprise() {
  return <Suspense><EnterpriseInner /></Suspense>;
}

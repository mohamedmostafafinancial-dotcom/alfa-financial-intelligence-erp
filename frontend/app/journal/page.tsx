"use client";
import { useEffect, useState } from "react";
import Shell from "../../lib/Shell";
import { apiGet, apiPost } from "../../lib/api";
import { fmtMoney } from "../../lib/format";
import { tr } from "../../lib/i18n";

const ACTIONS = ["submit", "approve", "post", "reverse"] as const;

export default function Journal() {
  const [entries, setEntries] = useState<any[]>([]);
  const [status, setStatus] = useState("");
  const [msg, setMsg] = useState("");
  function load() { apiGet(`/journal?limit=100${status ? `&status=${status}` : ""}`).then(setEntries).catch(() => {}); }
  useEffect(load, [status]);
  async function act(ref: string, action: string) {
    try {
      await apiPost(`/journal/${ref}/${action}`, action === "reverse" ? { reason: "UI reversal" } : undefined);
      setMsg(`${ref}: ${action} OK`);
      load();
    } catch (e: any) { setMsg(`${ref}: ${e.message}`); }
  }
  return (
    <Shell>
      {(lang) => (
        <div>
          <div className="flex items-center gap-3 mb-3">
            <h1 className="text-xl font-bold text-navy">{tr("journal", lang)}</h1>
            <select className="border rounded p-1 text-sm" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All</option>
              {["DRAFT", "SUBMITTED", "APPROVED", "POSTED", "REJECTED"].map((s) => <option key={s}>{s}</option>)}
            </select>
            {msg && <span className="text-xs text-gray-500">{msg}</span>}
          </div>
          <div className="bg-white rounded-lg shadow overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="bg-navy text-white text-xs">
                <th className="p-2">Ref</th><th className="p-2">{lang === "ar" ? "التاريخ" : "Date"}</th>
                <th className="p-2">{lang === "ar" ? "البيان" : "Description"}</th>
                <th className="p-2">{lang === "ar" ? "الحالة" : "Status"}</th>
                <th className="p-2">{lang === "ar" ? "الإجمالي" : "Total"}</th><th className="p-2"></th>
              </tr></thead>
              <tbody>
                {entries.map((e) => (
                  <tr key={e.ref} className="border-b">
                    <td className="p-2 text-xs">{e.ref}</td>
                    <td className="p-2 text-xs">{e.date}</td>
                    <td className="p-2 text-xs">{e.description}</td>
                    <td className="p-2"><span className={`text-xs px-2 py-0.5 rounded ${e.status === "POSTED" ? "bg-green-100" : e.status === "SUBMITTED" ? "bg-yellow-100" : "bg-gray-100"}`}>{e.status}</span></td>
                    <td className="p-2 text-xs">{fmtMoney(e.total, lang)}</td>
                    <td className="p-2 text-xs flex gap-1">
                      {e.status === "DRAFT" && <button className="text-navy underline" onClick={() => act(e.ref, "submit")}>{tr("submit", lang)}</button>}
                      {e.status === "SUBMITTED" && <button className="text-navy underline" onClick={() => act(e.ref, "approve")}>{tr("approve", lang)}</button>}
                      {e.status === "APPROVED" && <button className="text-navy underline" onClick={() => act(e.ref, "post")}>{tr("post", lang)}</button>}
                      {e.status === "POSTED" && <button className="text-red-600 underline" onClick={() => act(e.ref, "reverse")}>{tr("reverse", lang)}</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Shell>
  );
}

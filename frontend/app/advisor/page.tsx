"use client";
import { useState } from "react";
import Shell from "../../lib/Shell";
import { apiPost } from "../../lib/api";
import { tr } from "../../lib/i18n";

export default function Advisor() {
  const [q, setQ] = useState("");
  const [log, setLog] = useState<{ q: string; a: string }[]>([]);
  async function ask(e: React.FormEvent) {
    e.preventDefault();
    const r = await apiPost("/advisor", { question: q });
    setLog([...log, { q, a: r.answer_ar && r.answer_en ? `${r.answer_ar}\n${r.answer_en}` : r.answer_en }]);
    setQ("");
  }
  return (
    <Shell>
      {(lang) => (
        <div className="max-w-3xl">
          <h1 className="text-xl font-bold text-navy mb-1">{tr("advisor", lang)}</h1>
          <p className="text-xs text-gray-500 mb-3">
            {lang === "ar"
              ? "مساعد قائم على قواعد محددة: كل رقم محسوب مباشرة من القيود المرحلة."
              : "Deterministic rule-based assistant: every figure is computed from the posted ledger."}
          </p>
          <div className="bg-white rounded-lg shadow p-4 mb-3 min-h-[300px]">
            {log.map((m, i) => (
              <div key={i} className="mb-3">
                <div className="text-sm font-bold text-navy">{m.q}</div>
                <div className="text-sm whitespace-pre-line bg-sand rounded p-2 mt-1">{m.a}</div>
              </div>
            ))}
          </div>
          <form onSubmit={ask} className="flex gap-2">
            <input className="border rounded flex-1 p-2" value={q} onChange={(e) => setQ(e.target.value)}
                   placeholder={lang === "ar" ? "ما هو صافي الربح؟ / cash forecast / DSO ..." : "net profit? cash forecast? DSO?"} />
            <button className="bg-gold text-white rounded px-4">{tr("ask", lang)}</button>
          </form>
        </div>
      )}
    </Shell>
  );
}

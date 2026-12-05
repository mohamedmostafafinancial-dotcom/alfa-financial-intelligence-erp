"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { API, apiGet, apiPost, headers } from "./api";
import { Lang, tr } from "./i18n";
import { FieldSpec, buildPayload, flatten, keyLabel, label, validateAll, validateField } from "./p4";

type Action = { key: string; en: string; ar: string; level: string; fields: FieldSpec[] };
type Resource = { key: string; en: string; ar: string; fields: FieldSpec[]; creatable: boolean; actions: Action[] };
type Calc = { key: string; en: string; ar: string; fields: FieldSpec[]; method_en: string; method_ar: string; level: string };
type Mod = {
  key: string; en: string; ar: string; resources: Resource[]; calcs: Calc[]; exports: { key: string; en: string; ar: string }[];
  can_edit: boolean; can_approve: boolean;
};

export async function download(path: string, name: string) {
  const r = await fetch(`${API}${path}`, { headers: headers() });
  if (!r.ok) { alert(`${r.status}: ${(await r.text()).slice(0, 200)}`); return; }
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  URL.revokeObjectURL(url);
}

function FormFields({ fields, values, setValues, errors, lang }: {
  fields: FieldSpec[]; values: Record<string, any>; setValues: (v: Record<string, any>) => void; errors: Record<string, string>; lang: Lang;
}) {
  return (
    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
      {fields.map((f) => (
        <label key={f.name} className="text-xs block">
          <span className="font-bold text-navy">{label(f, lang)}{f.required && f.default == null ? " *" : ""}</span>
          {f.type === "select" ? (
            <select className="border rounded w-full p-2 mt-1 text-sm" value={values[f.name] ?? ""} onChange={(e) => setValues({ ...values, [f.name]: e.target.value })}>
              <option value="">-</option>
              {(f.options || []).map((o) => <option key={String(o)} value={String(o)}>{String(o)}</option>)}
            </select>
          ) : f.type === "textarea" ? (
            <textarea dir="ltr" rows={3} className="border rounded w-full p-2 mt-1 text-sm font-mono" value={values[f.name] ?? ""} onChange={(e) => setValues({ ...values, [f.name]: e.target.value })} />
          ) : f.type === "bool" ? (
            <input type="checkbox" className="block mt-2" checked={!!values[f.name]} onChange={(e) => setValues({ ...values, [f.name]: e.target.checked })} />
          ) : (
            <input dir={f.type === "text" ? undefined : "ltr"} type={f.type === "date" ? "date" : "text"} inputMode={f.type === "number" ? "decimal" : undefined}
                   className="border rounded w-full p-2 mt-1 text-sm" value={values[f.name] ?? ""} onChange={(e) => setValues({ ...values, [f.name]: e.target.value })} />
          )}
          {errors[f.name] && <span className="text-red-600">{validateField(f, values[f.name], lang)}</span>}
        </label>
      ))}
    </div>
  );
}

function KV({ data }: { data: unknown }) {
  const rows = useMemo(() => flatten(data), [data]);
  return (
    <table className="text-xs w-full"><tbody>
      {rows.map(([k, v], i) => (<tr key={i} className="border-b"><td className="py-1 pe-3 text-gray-500 align-top" dir="ltr">{k}</td><td className="py-1 font-mono" dir="ltr">{v}</td></tr>))}
    </tbody></table>
  );
}

function Table({ rows, lang, extra }: { rows: Record<string, any>[]; lang: Lang; extra?: (r: Record<string, any>) => React.ReactNode }) {
  if (!rows.length) return <div className="text-sm text-gray-500 p-3">{tr("noRows", lang)}</div>;
  const heads = Object.keys(rows[0]).filter((h) => typeof rows[0][h] !== "object" || rows[0][h] === null);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead><tr className="bg-sand text-navy">{heads.map((h) => <th key={h} className="p-2 text-start">{h}</th>)}{extra && <th className="p-2">{tr("actions", lang)}</th>}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b">{heads.map((h) => <td key={h} className="p-2" dir="auto">{String(r[h] ?? "")}</td>)}{extra && <td className="p-2 whitespace-nowrap">{extra(r)}</td>}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ResourcePanel({ mod, res, lang }: { mod: Mod; res: Resource; lang: Lang }) {
  const [rows, setRows] = useState<Record<string, any>[]>([]);
  const [q, setQ] = useState("");
  const [vals, setVals] = useState<Record<string, any>>({});
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");
  const [open, setOpen] = useState<{ row: Record<string, any>; action: Action } | null>(null);
  const [avals, setAvals] = useState<Record<string, any>>({});
  const [aerrs, setAerrs] = useState<Record<string, string>>({});
  const load = useCallback(() => {
    apiGet(`/p4/${mod.key}/res/${res.key}?q=${encodeURIComponent(q)}`).then(setRows).catch((e) => setMsg(String(e.message)));
  }, [mod.key, res.key, q]);
  useEffect(() => { load(); }, [load]);
  async function create(e: React.FormEvent) {
    e.preventDefault();
    const er = validateAll(res.fields, vals, lang);
    setErrs(er);
    if (Object.keys(er).length) return;
    try { await apiPost(`/p4/${mod.key}/res/${res.key}`, buildPayload(res.fields, vals)); setMsg(tr("saved", lang)); setVals({}); load(); }
    catch (x: any) { setMsg(parseErr(x)); }
  }
  async function runAction() {
    if (!open) return;
    const er = validateAll(open.action.fields, avals, lang);
    setAerrs(er);
    if (Object.keys(er).length) return;
    try { await apiPost(`/p4/${mod.key}/res/${res.key}/${open.row.id}/${open.action.key}`, buildPayload(open.action.fields, avals)); setMsg(tr("saved", lang)); setOpen(null); setAvals({}); load(); }
    catch (x: any) { setMsg(parseErr(x)); }
  }
  const allowed = (a: Action) => (a.level === "approve" ? mod.can_approve : mod.can_edit);
  return (
    <div className="space-y-3">
      <div className="flex gap-2 items-center">
        <input className="border rounded p-2 text-sm w-64" placeholder={tr("search", lang)} value={q} onChange={(e) => setQ(e.target.value)} />
        <button className="bg-navy text-white text-xs px-3 py-2 rounded" onClick={() => download(`/p4/${mod.key}/export/${res.key}?fmt=xlsx&lang=${lang}`, `${mod.key}_${res.key}.xlsx`)}>{tr("exportExcel", lang)}</button>
        <button className="bg-navy text-white text-xs px-3 py-2 rounded" onClick={() => download(`/p4/${mod.key}/export/${res.key}?fmt=pdf&lang=${lang}`, `${mod.key}_${res.key}.pdf`)}>{tr("exportPdf", lang)}</button>
        {msg && <span className="text-xs text-gray-700">{msg}</span>}
      </div>
      <div className="bg-white rounded shadow">
        <Table rows={rows} lang={lang} extra={(r) => res.actions.filter(allowed).map((a) => (
          <button key={a.key} className="text-xs bg-gold text-white px-2 py-1 rounded me-1" onClick={() => { setOpen({ row: r, action: a }); setAvals({}); setAerrs({}); }}>{label(a, lang)}</button>
        ))} />
      </div>
      {open && (
        <div className="bg-white rounded shadow p-4 border-s-4 border-gold">
          <div className="font-bold text-navy mb-2">{label(open.action, lang)} #{open.row.id}</div>
          <FormFields fields={open.action.fields} values={avals} setValues={setAvals} errors={aerrs} lang={lang} />
          <div className="mt-3 flex gap-2">
            <button className="bg-navy text-white text-sm px-3 py-1 rounded" onClick={runAction}>{tr("confirm", lang)}</button>
            <button className="text-sm px-3 py-1 rounded border" onClick={() => setOpen(null)}>{tr("cancel", lang)}</button>
          </div>
        </div>
      )}
      {res.creatable && mod.can_edit && (
        <form onSubmit={create} className="bg-white rounded shadow p-4">
          <div className="font-bold text-navy mb-2">{tr("newRecord", lang)}: {label(res, lang)}</div>
          <FormFields fields={res.fields} values={vals} setValues={setVals} errors={errs} lang={lang} />
          <button className="mt-3 bg-gold text-white text-sm px-4 py-2 rounded">{tr("create", lang)}</button>
        </form>
      )}
      {res.creatable && !mod.can_edit && <div className="text-xs text-gray-500">{tr("readOnly", lang)}</div>}
    </div>
  );
}

function parseErr(x: any): string {
  const m = String(x?.message || x);
  try { const j = JSON.parse(m.slice(m.indexOf("{"))); return j.detail || m; } catch { return m; }
}

function CalcPanel({ mod, lang }: { mod: Mod; lang: Lang }) {
  const calcs = mod.calcs.filter((c) => (c.level === "view" ? true : c.level === "edit" ? mod.can_edit : mod.can_approve));
  const [k, setK] = useState(calcs[0]?.key || "");
  const c = calcs.find((x) => x.key === k);
  const [vals, setVals] = useState<Record<string, any>>({});
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [out, setOut] = useState<any>(null);
  const [err, setErr] = useState("");
  useEffect(() => { setVals({}); setOut(null); setErr(""); setErrs({}); }, [k]);
  if (!c) return <div className="text-sm">{tr("noRows", lang)}</div>;
  async function run(e: React.FormEvent) {
    e.preventDefault();
    const er = validateAll(c!.fields, vals, lang);
    setErrs(er);
    if (Object.keys(er).length) return;
    try { setErr(""); setOut(await apiPost(`/p4/${mod.key}/calc/${c!.key}`, buildPayload(c!.fields, vals))); }
    catch (x: any) { setOut(null); setErr(parseErr(x)); }
  }
  return (
    <div className="flex gap-4">
      <aside className="w-56 shrink-0 bg-white rounded shadow max-h-[60vh] overflow-y-auto">
        {calcs.map((x) => (
          <button key={x.key} onClick={() => setK(x.key)} className={`block w-full text-start px-3 py-2 text-xs border-b ${k === x.key ? "bg-sand font-bold text-navy" : ""}`}>{label(x, lang)}</button>
        ))}
      </aside>
      <section className="flex-1 space-y-3">
        <form onSubmit={run} className="bg-white rounded shadow p-4">
          <div className="font-bold text-navy mb-1">{label(c, lang)}</div>
          {(c.method_en || c.method_ar) && <div className="text-xs text-gray-500 mb-2">{tr("method", lang)}: {lang === "ar" ? c.method_ar || c.method_en : c.method_en}</div>}
          <FormFields fields={c.fields} values={vals} setValues={setVals} errors={errs} lang={lang} />
          <button className="mt-3 bg-gold text-white text-sm px-4 py-2 rounded">{tr("run", lang)}</button>
        </form>
        {err && <div className="bg-red-50 text-red-700 text-sm rounded p-3">{err}</div>}
        {out && <div className="bg-white rounded shadow p-4"><div className="font-bold text-navy mb-2">{tr("result", lang)}</div><KV data={out} /></div>}
      </section>
    </div>
  );
}

function Dashboard({ mod, lang }: { mod: Mod; lang: Lang }) {
  const [d, setD] = useState<any>(null);
  useEffect(() => { apiGet(`/p4/${mod.key}/dashboard`).then(setD).catch(() => setD(null)); }, [mod.key]);
  if (!d) return <div className="text-sm">{tr("loading", lang)}</div>;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {(d.cards || []).map((c: any, i: number) => (
          <div key={i} className="bg-white rounded shadow p-3"><div className="text-[11px] text-gray-500">{keyLabel(c.key, lang)}</div><div className="text-lg font-bold text-navy" dir="ltr">{typeof c.value === "number" ? c.value.toLocaleString("en-US", { maximumFractionDigits: 2 }) : String(c.value)}</div></div>
        ))}
      </div>
      {(d.tables || []).map((t: any, i: number) => (
        <div key={i} className="bg-white rounded shadow"><div className="p-2 font-bold text-navy text-sm">{keyLabel(t.key, lang)}</div><Table rows={t.rows || []} lang={lang} /></div>
      ))}
    </div>
  );
}

export default function ModuleWorkspace({ moduleKey, lang }: { moduleKey: string; lang: Lang }) {
  const [mods, setMods] = useState<Mod[] | null>(null);
  const [tab, setTab] = useState("dash");
  const [trail, setTrail] = useState<any[]>([]);
  useEffect(() => { apiGet("/p4/modules").then(setMods).catch(() => setMods([])); }, []);
  const mod = mods?.find((m) => m.key === moduleKey);
  useEffect(() => { setTab("dash"); }, [moduleKey]);
  useEffect(() => { if (tab === "trail" && mod) apiGet(`/p4/${mod.key}/trail`).then(setTrail).catch(() => setTrail([])); }, [tab, mod]);
  if (!mods) return <div>{tr("loading", lang)}</div>;
  if (!mod) return <div className="bg-white rounded p-4 text-red-700">403 / 404</div>;
  const tabs = [["dash", tr("tabDashboard", lang)], ...mod.resources.map((r) => ["r:" + r.key, label(r, lang)]), ["calc", tr("tabCalc", lang)], ["trail", tr("tabTrail", lang)], ["exp", tr("tabExport", lang)]];
  return (
    <div className="space-y-3">
      <h1 className="text-lg font-bold text-navy">{label(mod, lang)}</h1>
      <div className="flex flex-wrap gap-1 border-b">
        {tabs.map(([k, l]) => (
          <button key={k} onClick={() => setTab(k)} className={`px-3 py-2 text-xs ${tab === k ? "bg-navy text-white rounded-t" : "text-navy"}`}>{l}</button>
        ))}
      </div>
      {tab === "dash" && <Dashboard mod={mod} lang={lang} />}
      {tab.startsWith("r:") && <ResourcePanel key={tab} mod={mod} res={mod.resources.find((r) => "r:" + r.key === tab)!} lang={lang} />}
      {tab === "calc" && <CalcPanel mod={mod} lang={lang} />}
      {tab === "trail" && <div className="bg-white rounded shadow"><Table rows={trail} lang={lang} /></div>}
      {tab === "exp" && (
        <div className="bg-white rounded shadow p-4 space-y-2">
          {[...mod.exports.map((e) => ({ key: e.key, en: e.en, ar: e.ar })), ...mod.resources.map((r) => ({ key: r.key, en: r.en, ar: r.ar }))].map((e) => (
            <div key={e.key} className="flex items-center gap-2 text-sm">
              <span className="w-64">{label(e, lang)}</span>
              <button className="bg-navy text-white text-xs px-3 py-1 rounded" onClick={() => download(`/p4/${mod.key}/export/${e.key}?fmt=xlsx&lang=${lang}`, `${mod.key}_${e.key}.xlsx`)}>{tr("downloadXlsx", lang)}</button>
              <button className="bg-navy text-white text-xs px-3 py-1 rounded" onClick={() => download(`/p4/${mod.key}/export/${e.key}?fmt=pdf&lang=${lang}`, `${mod.key}_${e.key}.pdf`)}>{tr("downloadPdf", lang)}</button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

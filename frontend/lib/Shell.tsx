"use client";
import { useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import { getSession, clearSession, apiGet } from "./api";
import { tr, Lang } from "./i18n";

const NAV = ["dashboard", "reports", "enterprise", "modeling", "journal", "forecast", "scenarios", "advisor", "audit", "validation", "security"] as const;
const HREF: Record<string, string> = {
  dashboard: "/", reports: "/reports", enterprise: "/enterprise", modeling: "/modeling", journal: "/journal",
  forecast: "/reports?key=forecast-13-week", scenarios: "/reports?key=scenario-comparison", advisor: "/advisor",
  audit: "/reports?key=audit-trail", validation: "/reports?key=kpi-pack", security: "/security",
};

export default function Shell({ children }: { children: (lang: Lang) => React.ReactNode }) {
  const [lang, setLang] = useState<Lang>("ar");
  const [ready, setReady] = useState(false);
  const [mods, setMods] = useState<{ key: string; en: string; ar: string }[]>([]);
  const router = useRouter();
  const path = usePathname();
  useEffect(() => { if (getSession()) apiGet("/p4/modules").then(setMods).catch(() => {}); }, []);
  useEffect(() => {
    if (!getSession()) router.replace("/login");
    else setReady(true);
  }, [router]);
  useEffect(() => {
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    document.documentElement.lang = lang;
  }, [lang]);
  if (!ready) return null;
  const s = getSession();
  return (
    <div className="min-h-screen">
      <header className="bg-navy text-white px-4 py-3 flex items-center justify-between shadow">
        <div>
          <div className="font-bold">{tr("appName", lang)}</div>
          <div className="text-xs text-gold">{tr("company", lang)} - {tr("fictional", lang)}</div>
        </div>
        <div className="flex items-center gap-3 text-sm">
          <span>{lang === "ar" ? s?.full_name_ar : s?.full_name} ({s?.role})</span>
          <button className="bg-navyLight px-2 py-1 rounded" onClick={() => setLang(lang === "ar" ? "en" : "ar")}>
            {lang === "ar" ? "EN" : "عربي"}
          </button>
          <button className="bg-navyLight px-2 py-1 rounded" onClick={() => { clearSession(); router.replace("/login"); }}>
            {tr("logout", lang)}
          </button>
        </div>
      </header>
      <nav className="bg-white shadow-sm px-4 py-2 flex gap-4 text-sm overflow-x-auto">
        {NAV.map((k) => (
          <a key={k} href={HREF[k]} className={`whitespace-nowrap ${path === HREF[k] ? "text-gold font-bold" : "text-navy"}`}>
            {tr(k, lang)}
          </a>
        ))}
      </nav>
      <nav className="bg-sand px-4 py-2 flex gap-4 text-xs overflow-x-auto" aria-label={tr("modulesTitle", lang)}>
        <a href="/report-center" className={`whitespace-nowrap ${path === "/report-center" ? "text-gold font-bold" : "text-navy"}`}>{tr("reportCenter", lang)}</a>
        {mods.map((m) => (
          <a key={m.key} href={`/m/${m.key}`} className={`whitespace-nowrap ${path === `/m/${m.key}` ? "text-gold font-bold" : "text-navy"}`}>{lang === "ar" ? m.ar : m.en}</a>
        ))}
      </nav>
      <main className="p-4 max-w-7xl mx-auto">{children(lang)}</main>
    </div>
  );
}

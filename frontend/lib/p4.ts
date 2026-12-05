// Pure helpers for the v2.2.0 module workspace (unit-tested in tests/p4.test.ts).
import type { Lang } from "./i18n";

export type FieldSpec = {
  name: string; type: "text" | "number" | "date" | "select" | "textarea" | "bool";
  en: string; ar: string; required: boolean; options?: string[] | null; min?: number | null; default?: unknown;
};

export const label = (x: { en: string; ar: string }, lang: Lang) => (lang === "ar" ? x.ar || x.en : x.en);

/** Client-side validation. The server validates again; this only gives faster feedback. */
export function validateField(f: FieldSpec, raw: unknown, lang: Lang): string {
  const v = raw === undefined || raw === null ? "" : String(raw).trim();
  const ar = lang === "ar";
  if (v === "") {
    return f.required && (f.default === null || f.default === undefined) && f.type !== "bool"
      ? (ar ? "هذا الحقل مطلوب" : "This field is required") : "";
  }
  if (f.type === "number") {
    const n = Number(v);
    if (!isFinite(n)) return ar ? "أدخل رقماً صحيحاً" : "Enter a valid number";
    if (f.min !== null && f.min !== undefined && n < f.min) return ar ? `الحد الأدنى ${f.min}` : `Minimum is ${f.min}`;
  }
  if (f.type === "date" && !/^\d{4}-\d{2}-\d{2}$/.test(v)) return ar ? "صيغة التاريخ YYYY-MM-DD" : "Use YYYY-MM-DD";
  if (f.type === "select" && f.options && !f.options.map(String).includes(v)) return ar ? "اختر قيمة من القائمة" : "Pick a listed value";
  return "";
}

export function validateAll(fields: FieldSpec[], values: Record<string, unknown>, lang: Lang): Record<string, string> {
  const errs: Record<string, string> = {};
  for (const f of fields) {
    const e = validateField(f, values[f.name], lang);
    if (e) errs[f.name] = e;
  }
  return errs;
}

export function buildPayload(fields: FieldSpec[], values: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of fields) {
    const v = values[f.name];
    if (f.type === "bool") { out[f.name] = !!v; continue; }
    if (v === undefined || v === null || String(v).trim() === "") continue;
    out[f.name] = f.type === "number" ? Number(v) : String(v).trim();
  }
  return out;
}

export type Row = [string, string];
/** Flatten any JSON result into key/value rows so every calculator result can be shown and exported. */
export function flatten(obj: unknown, prefix = "", out: Row[] = []): Row[] {
  if (obj === null || obj === undefined) { out.push([prefix, ""]); return out; }
  if (Array.isArray(obj)) {
    if (obj.length === 0) out.push([prefix, "[]"]);
    obj.forEach((x, i) => flatten(x, `${prefix}[${i + 1}]`, out));
    return out;
  }
  if (typeof obj === "object") {
    for (const [k, v] of Object.entries(obj as Record<string, unknown>)) flatten(v, prefix ? `${prefix}.${k}` : k, out);
    return out;
  }
  out.push([prefix, typeof obj === "number" ? fmtNum(obj) : String(obj)]);
  return out;
}

export function fmtNum(n: number): string {
  return Number.isInteger(n) ? n.toLocaleString("en-US") : n.toLocaleString("en-US", { maximumFractionDigits: 4 });
}

export function rowsToCsv(rows: Record<string, unknown>[]): string {
  if (!rows.length) return "";
  const heads = Object.keys(rows[0]);
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  return [heads.map(esc).join(","), ...rows.map((r) => heads.map((h) => esc(r[h])).join(","))].join("\n");
}

export const DEMO_LABEL = "DEMO DATA – NOT REAL COMPANY FINANCIAL INFORMATION";

const KEY_AR: Record<string, string> = {"alerts": "تنبيهات", "annual": "سنوي", "approved": "معتمد", "ar_aging": "أعمار الذمم المدينة", "ar_overdue_total": "إجمالي المتأخرات", "awaiting_review": "بانتظار المراجعة", "bank_batches": "دفعات البنك", "cash": "النقد", "ccc": "دورة التحويل النقدي", "completion_pct": "نسبة الإنجاز %", "current_ratio": "نسبة التداول", "customers_over_limit": "عملاء تجاوزوا الحد", "debt_to_equity": "الدين إلى حقوق الملكية", "dio": "أيام المخزون", "dpo": "أيام الدائنين", "drafts_awaiting_approval": "مسودات بانتظار الاعتماد", "dso": "أيام المدينين", "duplicate_invoice_groups": "مجموعات فواتير مكررة", "ebitda": "EBITDA", "engagements": "ارتباطات المراجعة", "entities": "الكيانات", "equity": "حقوق الملكية", "etl_runs": "عمليات التحميل", "facilities": "التسهيلات", "gross_profit": "مجمل الربح", "high_risk": "مخاطر عالية", "ifrs15_contracts": "عقود IFRS 15", "integration_status": "حالة التكامل", "integrity": "فحوص السلامة", "leases": "عقود الإيجار", "missing_evidence": "أدلة ناقصة", "monthly": "شهري", "net_profit": "صافي الربح", "open_orders": "أوامر مفتوحة", "overdue_alerts": "تنبيهات التأخر", "policies": "السياسات", "policies_pending_review": "سياسات بانتظار المراجعة", "production_orders": "أوامر الإنتاج", "project_profitability": "ربحية المشاريع", "projects": "المشاريع", "quarterly": "ربع سنوي", "queued_or_failed": "في الانتظار أو فاشلة", "quick_ratio": "النسبة السريعة", "report_types": "أنواع التقارير", "reports": "التقارير", "revaluations": "إعادة التقييم", "revenue": "الإيرادات", "runs": "التشغيلات", "saved_valuations": "تقييمات محفوظة", "total_assets": "إجمالي الأصول", "unlinked_cost_records": "تكاليف غير مرتبطة بقيد", "unresolved_findings": "ملاحظات مفتوحة", "unverified_rates": "نسب غير موثقة", "versions": "الإصدارات", "views": "العروض", "zatca_environment": "بيئة ZATCA", "zatca_production_certified": "اعتماد إنتاج ZATCA"};

/** Human label for a dashboard key: Arabic from the dictionary, otherwise a readable English form. */
export function keyLabel(k: string, lang: Lang): string {
  if (lang === "ar" && KEY_AR[k]) return KEY_AR[k];
  const s = k.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

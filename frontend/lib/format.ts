export function fmtMoney(v: number | null | undefined, lang: "ar" | "en" = "en"): string {
  if (v === null || v === undefined) return "-";
  return new Intl.NumberFormat(lang === "ar" ? "ar-SA" : "en-US", { maximumFractionDigits: 0 }).format(v);
}
export function fmtValue(v: unknown, fmt: string, lang: "ar" | "en"): string {
  if (v === null || v === undefined) return "-";
  if (fmt === "money") return fmtMoney(Number(v), lang);
  if (fmt === "pct") return `${Number(v).toFixed(1)}%`;
  return String(v);
}

export type Lang = "ar" | "en";
export const t: Record<string, { ar: string; en: string }> = {
  appName: { ar: "ألفا - الذكاء المالي و ERP", en: "ALFA Financial Intelligence & ERP" },
  company: { ar: "شركة ألفا للخدمات المتكاملة", en: "ALFA Integrated Services Company" },
  fictional: { ar: "بيانات توضيحية وهمية", en: "Fictional demonstration data" },
  login: { ar: "تسجيل الدخول", en: "Sign in" },
  username: { ar: "اسم المستخدم", en: "Username" },
  password: { ar: "كلمة المرور", en: "Password" },
  dashboard: { ar: "لوحة المؤشرات", en: "Dashboard" },
  reports: { ar: "التقارير", en: "Reports" },
  journal: { ar: "القيود", en: "Journal" },
  forecast: { ar: "التوقعات", en: "Forecast" },
  scenarios: { ar: "السيناريوهات", en: "Scenarios" },
  advisor: { ar: "المستشار المالي", en: "CFO Assistant" },
  audit: { ar: "سجل التدقيق", en: "Audit Trail" },
  validation: { ar: "التسويات", en: "Reconciliations" },
  logout: { ar: "خروج", en: "Sign out" },
  exportExcel: { ar: "تصدير Excel", en: "Export Excel" },
  exportPdf: { ar: "تصدير PDF", en: "Export PDF" },
  search: { ar: "بحث", en: "Search" },
  submit: { ar: "ترحيل للاعتماد", en: "Submit" },
  approve: { ar: "اعتماد", en: "Approve" },
  post: { ar: "ترحيل", en: "Post" },
  reverse: { ar: "عكس", en: "Reverse" },
  ask: { ar: "اسأل", en: "Ask" },
  sar: { ar: "ر.س", en: "SAR" },
};
export function tr(key: string, lang: Lang): string {
  return (t[key] || { ar: key, en: key })[lang];
}

"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { API, saveSession } from "../../lib/api";

export default function Login() {
  const [u, setU] = useState("finance.manager");
  const [p, setP] = useState("");
  const [err, setErr] = useState("");
  const router = useRouter();
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const r = await fetch(`${API}/auth/login`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: u, password: p }),
    });
    if (!r.ok) { setErr("بيانات الدخول غير صحيحة"); return; }
    saveSession(await r.json());
    router.replace("/");
  }
  return (
    <div className="min-h-screen flex items-center justify-center bg-navy">
      <form onSubmit={submit} className="bg-white rounded-xl shadow-xl p-8 w-96">
        <h1 className="text-navy font-bold text-lg mb-1">ألفا - الذكاء المالي و ERP</h1>
        <p className="text-xs text-gray-500 mb-4">شركة ألفا للخدمات المتكاملة - بيانات توضيحية وهمية | ALFA ERP demo</p>
        <label className="block text-sm mb-1">اسم المستخدم</label>
        <input className="border rounded w-full p-2 mb-3" value={u} onChange={(e) => setU(e.target.value)} dir="ltr" />
        <label className="block text-sm mb-1">كلمة المرور</label>
        <input type="password" className="border rounded w-full p-2 mb-3" value={p} onChange={(e) => setP(e.target.value)} dir="ltr" />
        {err && <div className="text-red-600 text-sm mb-2">{err}</div>}
        <button className="bg-gold text-white rounded w-full py-2 font-bold">تسجيل الدخول</button>
        <p className="text-[11px] text-gray-400 mt-3">
          Demo credentials (see README): system.admin / finance.manager / chief.accountant / accountant /
          cost.controller / internal.auditor / executive - password Demo@2025!
        </p>
      </form>
    </div>
  );
}

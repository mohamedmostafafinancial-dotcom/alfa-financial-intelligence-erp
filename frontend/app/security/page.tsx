"use client";
import { useEffect, useState } from "react";
import Shell from "../../lib/Shell";
import { apiGet, apiPost, API, headers } from "../../lib/api";
import { tr } from "../../lib/i18n";

export default function Security() {
  const [sessions, setSessions] = useState<any[]>([]);
  const [approvals, setApprovals] = useState<any[]>([]);
  const [mfa, setMfa] = useState<any>(null);
  const [msg, setMsg] = useState("");
  const reload = () => {
    apiGet("/p2/security/sessions").then(setSessions).catch(() => setSessions([]));
    apiGet("/p2/approvals").then(setApprovals).catch(() => setApprovals([]));
  };
  useEffect(reload, []);
  const revoke = async (jti: string) => {
    await fetch(`${API}/p2/security/sessions/${jti}`, { method: "DELETE", headers: headers() });
    reload();
  };
  const enrollMfa = async () => {
    const r = await apiPost("/p2/security/mfa/enroll");
    setMfa(r);
  };
  const backup = async () => {
    const r = await apiPost("/p2/security/backup");
    setMsg(`Backup: ${r.file} (sha256 ${String(r.sha256).slice(0, 12)}...)`);
  };
  return (
    <Shell>
      {(lang) => (
        <div className="space-y-4">
          <div className="bg-white rounded-lg shadow p-4">
            <h1 className="font-bold text-navy mb-2">{tr("mfa", lang)}</h1>
            <button onClick={enrollMfa} className="bg-navy text-white text-sm px-4 py-1 rounded">{tr("enable", lang)}</button>
            {mfa && (
              <div className="text-xs mt-2 break-all">
                <div>{mfa.otpauth}</div>
                <div className="text-gray-500 mt-1">
                  {lang === "ar"
                    ? "أضف السر إلى تطبيق المصادقة ثم أكد برمز من التطبيق عبر /api/p2/security/mfa/confirm"
                    : "Add the secret to an authenticator app, then confirm with a code via /api/p2/security/mfa/confirm"}
                </div>
              </div>
            )}
          </div>
          <div className="bg-white rounded-lg shadow p-4">
            <div className="flex items-center justify-between mb-2">
              <h1 className="font-bold text-navy">{tr("sessions", lang)}</h1>
              <button onClick={backup} className="bg-gold text-white text-sm px-4 py-1 rounded">{tr("backup", lang)}</button>
            </div>
            {msg && <p className="text-xs text-green-700 mb-2">{msg}</p>}
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-navy text-white">
                  {["User", "Session", "Created", "Last seen", "Status", ""].map((c) => (
                    <th key={c} className="px-2 py-1 text-xs">{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sessions.map((s) => (
                  <tr key={s.jti} className="border-b">
                    <td className="px-2 py-1 text-xs">{s.username}</td>
                    <td className="px-2 py-1 text-xs">{s.jti.slice(0, 8)}...</td>
                    <td className="px-2 py-1 text-xs">{s.created_at}</td>
                    <td className="px-2 py-1 text-xs">{s.last_seen}</td>
                    <td className="px-2 py-1 text-xs">{s.revoked ? "Revoked" : "Active"}</td>
                    <td className="px-2 py-1 text-xs">
                      {!s.revoked && (
                        <button onClick={() => revoke(s.jti)} className="text-red-600 underline">{tr("revoke", lang)}</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="bg-white rounded-lg shadow p-4">
            <h1 className="font-bold text-navy mb-2">{tr("approvals", lang)}</h1>
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-navy text-white">
                  {["#", "Kind", "Description", "Amount", "By", "Status"].map((c) => (
                    <th key={c} className="px-2 py-1 text-xs">{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {approvals.map((a) => (
                  <tr key={a.id} className="border-b">
                    <td className="px-2 py-1 text-xs">{a.id}</td>
                    <td className="px-2 py-1 text-xs">{a.kind}</td>
                    <td className="px-2 py-1 text-xs">{a.description}</td>
                    <td className="px-2 py-1 text-xs">{a.amount?.toLocaleString()}</td>
                    <td className="px-2 py-1 text-xs">{a.requested_by}</td>
                    <td className="px-2 py-1 text-xs">{a.status}</td>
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

export const API = "/backend";
export function headers(): HeadersInit {
  const tok = typeof window !== "undefined" ? localStorage.getItem("alfa_token") : null;
  return tok ? { Authorization: `Bearer ${tok}` } : {};
}
export async function apiGet(path: string) {
  const r = await fetch(`${API}${path}`, { headers: headers() });
  if (r.status === 401 && typeof window !== "undefined") window.location.href = "/login";
  if (!r.ok) throw new Error(`${r.status}`);
  return r.json();
}
export async function apiPost(path: string, body?: unknown) {
  const r = await fetch(`${API}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers() },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`);
  return r.json();
}
export type Session = { token: string; username: string; full_name: string; full_name_ar: string; role: string };
export function getSession(): Session | null {
  if (typeof window === "undefined") return null;
  const token = localStorage.getItem("alfa_token");
  if (!token) return null;
  return {
    token,
    username: localStorage.getItem("alfa_user") || "",
    full_name: localStorage.getItem("alfa_name") || "",
    full_name_ar: localStorage.getItem("alfa_name_ar") || "",
    role: localStorage.getItem("alfa_role") || "",
  };
}
export function saveSession(s: Session) {
  localStorage.setItem("alfa_token", s.token);
  localStorage.setItem("alfa_user", s.username);
  localStorage.setItem("alfa_name", s.full_name);
  localStorage.setItem("alfa_name_ar", s.full_name_ar);
  localStorage.setItem("alfa_role", s.role);
}
export function clearSession() {
  ["alfa_token", "alfa_user", "alfa_name", "alfa_name_ar", "alfa_role"].forEach((k) => localStorage.removeItem(k));
}

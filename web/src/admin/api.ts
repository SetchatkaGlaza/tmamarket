export type Flag = { code: string; level: "block" | "warn" | "info"; text: string; reason?: string; ref?: number | null };
export type Ai = {
  verdict: "approve" | "review" | "reject"; reason: string; summary: string; category_ok: boolean; suggested_category: string;
  handmade: number; fixes: string[]; model: string; tokens?: [number, number]; twin?: boolean;
};
export type Photo = { id: number; url: string; thumb: string; w: number; h: number };
export type ModListing = {
  id: number; title: string; price: number; price_kind: string; category: string; category_ru: string; city: string;
  availability: string; description: string; delivery_ru: string[]; photos: Photo[]; status: string; status_ru: string;
  created_at: string; published_at: string | null; views: number; reject_reason: string; highlight: boolean; top: boolean;
  seller: { id: number; name: string; username: string | null; city: string; since: string; listings: number };
  flags: Flag[]; ai: Ai; risk: number; thumb: string | null;
  author_stats?: { approved: number; rejected: number; active: number; trusted: boolean };
  similar?: { id: number; title: string; status: string; author: string; distance: number; thumb: string | null }[];
  reports?: { reason: string; comment: string; at: string }[];
  waiting_min?: number;
};

const TOKEN = "kr-admin-token";
export const auth = {
  get: () => localStorage.getItem(TOKEN) || "",
  set: (t: string) => localStorage.setItem(TOKEN, t),
  clear: () => localStorage.removeItem(TOKEN),
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const t = auth.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  let body = init.body;
  if (init.json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(init.json); }
  const r = await fetch(`/api/admin${path}`, { ...init, body, headers });
  if (!r.ok) {
    let msg = `Ошибка ${r.status}`;
    try { const d = await r.json(); if (typeof d.detail === "string") msg = d.detail; } catch { /* */ }
    throw new ApiError(r.status, msg);
  }
  return r.json() as Promise<T>;
}

const nf = new Intl.NumberFormat("ru-RU");
export const rub = (n: number) => `${nf.format(n)} ₽`;
export const num = (n: number) => nf.format(n);
export const priceOf = (l: { price: number; price_kind: string }) =>
  l.price_kind === "free" ? "Даром" : (l.price_kind === "from" ? "от " : "") + rub(l.price);
export const dt = (iso: string | null) => (iso ? new Date(iso).toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—");
export const waited = (min: number) => (min < 60 ? `${min} мин` : min < 1440 ? `${Math.floor(min / 60)} ч ${min % 60} мин` : `${Math.floor(min / 1440)} дн`);

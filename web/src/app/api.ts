import { tg } from "./tg";

export type Photo = { id: number; url: string; thumb: string; w: number; h: number };
export type Card = {
  id: number; title: string; price: number; price_kind: "fixed" | "from" | "free"; category: string; city: string;
  availability: "ready" | "order"; thumb: string | null; photos: number; highlight: boolean; top: boolean;
  published_at: string | null; bumped_at: string | null; fav: boolean;
};
export type Seller = { id: number; name: string; username: string | null; city: string; since: string; listings: number };
export type Full = Omit<Card, "photos"> & {
  photos: Photo[]; description: string; delivery: string[]; delivery_ru: string[]; category_ru: string; views: number;
  status: Status; status_ru: string; created_at: string; own: boolean; seller: Seller; reject_reason: string;
  highlight_until: string | null; top_until: string | null; more?: Card[];
};
export type Status = "draft" | "pending" | "active" | "rejected" | "sold" | "archived" | "hidden";
export type Category = { slug: string; name: string; emoji: string; count: number };
export type Product = { code: string; title: string; desc: string; days: number; stars: number };
export type Meta = {
  categories: Category[]; cities: string[]; delivery: Record<string, string>; report_reasons: Record<string, string>;
  products: Product[]; bot_username: string; max_photos: number; max_upload_mb: number; demo: boolean;
};
export type Me = {
  id: number; name: string; username: string | null; city: string; counts: Record<string, number>;
  favorites: number; subscriptions: number; trusted: boolean; banned: boolean;
};
export type Flag = { code: string; level: "block" | "warn" | "info"; text: string };
export type Sub = { id: number; query: string; category: string; city: string; price_max: number; title: string; sent: number };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { Authorization: `tma ${tg?.initData ?? ""}` };
  let body = init.body;
  if (init.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  }
  const r = await fetch(`/api${path}`, { ...init, body, headers: { ...headers, ...(init.headers as object) } });
  if (!r.ok) {
    let msg = `Ошибка ${r.status}`;
    try {
      const d = await r.json();
      if (typeof d.detail === "string") msg = d.detail;
      else if (Array.isArray(d.detail)) msg = d.detail.map((x: { msg: string }) => x.msg).join("; ");
    } catch { /* не JSON */ }
    throw new ApiError(r.status, msg);
  }
  return r.json() as Promise<T>;
}

export const qs = (o: Record<string, string | number | undefined>) =>
  Object.entries(o).filter(([, v]) => v !== undefined && v !== "" && v !== 0)
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");

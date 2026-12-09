import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { Card } from "./api";
import { haptic, inTelegram, tg } from "./tg";
import { price } from "./util";

/* ---------- MainButton / BackButton: нативные в Telegram, свои — вне его */

export function MainButton(p: { text: string; onClick: () => void; disabled?: boolean; progress?: boolean; color?: string }) {
  const cb = useRef(p.onClick);
  cb.current = p.onClick;
  useEffect(() => {
    const w = tg;
    if (!inTelegram || !w) return;
    const h = () => cb.current();
    w.MainButton.onClick(h);
    return () => { w.MainButton.offClick(h); w.MainButton.hide(); };
  }, []);
  useEffect(() => {
    if (!inTelegram || !tg) return;
    const bc = tg.themeParams.button_color || "#b5452f";
    tg.MainButton.setParams({
      text: p.text, is_visible: true, is_active: !p.disabled,
      color: p.disabled ? (tg.themeParams.hint_color || "#a9a39b") : (p.color || bc),
      text_color: tg.themeParams.button_text_color || "#ffffff",
    });
    if (p.progress) tg.MainButton.showProgress(false); else tg.MainButton.hideProgress();
  }, [p.text, p.disabled, p.progress, p.color]);
  if (inTelegram) return null;
  return (
    <div className="mb-fallback">
      <button className="btn primary wide" disabled={p.disabled || p.progress} onClick={p.onClick}
              style={p.color ? { background: p.color } : undefined}>
        {p.progress ? "…" : p.text}
      </button>
    </div>
  );
}

export function BackButton({ onClick }: { onClick: () => void }) {
  const cb = useRef(onClick);
  cb.current = onClick;
  useEffect(() => {
    const w = tg;
    if (!inTelegram || !w) return;
    const h = () => cb.current();
    w.BackButton.onClick(h);
    w.BackButton.show();
    return () => { w.BackButton.offClick(h); w.BackButton.hide(); };
  }, []);
  if (inTelegram) return null;
  return <button className="back-fallback" onClick={onClick} aria-label="Назад">‹ Назад</button>;
}

/* ---------- тосты */

const ToastCtx = createContext<(t: string, kind?: "ok" | "err") => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastHost({ children }: { children: ReactNode }) {
  const [t, setT] = useState<{ text: string; kind: string; id: number } | null>(null);
  const show = (text: string, kind: "ok" | "err" = "ok") => {
    haptic(kind === "err" ? "error" : "success");
    const id = Date.now();
    setT({ text, kind, id });
    setTimeout(() => setT((cur) => (cur?.id === id ? null : cur)), 2600);
  };
  return (
    <ToastCtx.Provider value={show}>
      {children}
      {t && <div className={`toast ${t.kind}`} role="status">{t.text}</div>}
    </ToastCtx.Provider>
  );
}

/* ---------- нижняя шторка */

export function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="sheet-bg" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={title}>
        <div className="sheet-grip" />
        <div className="sheet-head">
          <b>{title}</b>
          <button className="icon-btn" onClick={onClose} aria-label="Закрыть">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

/* ---------- карточки ленты */

export function Grid({ items, onOpen, onFav }: { items: Card[]; onOpen: (id: number) => void; onFav?: (c: Card) => void }) {
  return (
    <div className="grid">
      {items.map((c) => (
        <article key={c.id} className={`card${c.highlight ? " hl" : ""}`} onClick={() => onOpen(c.id)}>
          <div className="ph">
            {c.thumb ? <img src={c.thumb} alt="" loading="lazy" /> : <div className="ph-empty">нет фото</div>}
            {c.top && <span className="badge top">ТОП</span>}
            {c.photos > 1 && <span className="badge cnt">{c.photos} фото</span>}
            {onFav && (
              <button className={`fav${c.fav ? " on" : ""}`} aria-label="В избранное"
                      onClick={(e) => { e.stopPropagation(); onFav(c); }}>{c.fav ? "♥" : "♡"}</button>
            )}
          </div>
          <div className="body">
            <div className="price">{price(c)}</div>
            <div className="title">{c.title}</div>
            <div className="meta">{c.city}{c.availability === "order" ? " · на заказ" : ""}</div>
          </div>
        </article>
      ))}
    </div>
  );
}

export function Empty({ icon, title, text, children }: { icon: string; title: string; text?: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <div className="empty-ic">{icon}</div>
      <b>{title}</b>
      {text && <p>{text}</p>}
      {children}
    </div>
  );
}

export function Skeleton({ n = 6 }: { n?: number }) {
  return (
    <div className="grid">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="card sk"><div className="ph" /><div className="body"><i /><i /><i /></div></div>
      ))}
    </div>
  );
}

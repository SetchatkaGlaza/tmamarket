import { useEffect, useState } from "react";
import type { Nav } from "./App";
import { api, type Full, type Status } from "./api";
import { confirmAsk, haptic, payInvoice } from "./tg";
import { Empty, Sheet, useToast } from "./ui";
import { price, STAR_RUB, until } from "./util";

const GROUPS: { id: string; label: string; st: Status[] }[] = [
  { id: "active", label: "Активные", st: ["active"] },
  { id: "pending", label: "На модерации", st: ["pending", "hidden"] },
  { id: "rejected", label: "Отклонённые", st: ["rejected"] },
  { id: "done", label: "Продано и архив", st: ["sold", "archived"] },
];

export function StatusBadge({ s, label }: { s: Status; label: string }) {
  return <span className={`st st-${s}`}>{label}</span>;
}

export function My({ nav }: { nav: Nav }) {
  const [items, setItems] = useState<Full[] | null>(null);
  const [g, setG] = useState("active");
  const [promote, setPromote] = useState<Full | null>(null);
  const toast = useToast();

  const load = () => api<{ items: Full[] }>("/my/listings").then((d) => {
    setItems(d.items);
    nav.refreshMe();
    return d.items;
  });
  useEffect(() => {
    load().then((xs) => { // открываем вкладку, где есть что-то свежее
      if (!xs.some((x) => x.status === "active") && xs.some((x) => x.status === "pending")) setG("pending");
    }).catch((e) => toast(e.message, "err"));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const setStatus = async (l: Full, status: string, ask?: string) => {
    if (ask && !(await confirmAsk(ask))) return;
    try {
      await api(`/listings/${l.id}/status`, { method: "POST", json: { status } });
      toast(status === "sold" ? "Поздравляем с продажей! 🎉" : status === "active" ? "Объявление снова в ленте" : "Снято с публикации");
      load();
    } catch (e) { toast((e as Error).message, "err"); }
  };
  const remove = async (l: Full) => {
    if (!(await confirmAsk("Удалить объявление насовсем?"))) return;
    try { await api(`/listings/${l.id}`, { method: "DELETE" }); toast("Удалено"); load(); }
    catch (e) { toast((e as Error).message, "err"); }
  };

  if (!items) return <div className="page"><div className="fatal"><div className="spinner" /></div></div>;
  const cur = GROUPS.find((x) => x.id === g)!;
  const shown = items.filter((x) => cur.st.includes(x.status));

  return (
    <div className="page my">
      <header className="page-head">
        <h2>Мои объявления</h2>
        {nav.me.trusted && <span className="trusted" title="Объявления без нарушений публикуются сразу">✓ проверенный мастер</span>}
      </header>
      <div className="seg tabs">
        {GROUPS.map((x) => {
          const n = items.filter((i) => x.st.includes(i.status)).length;
          return <button key={x.id} className={g === x.id ? "on" : ""} onClick={() => { haptic("select"); setG(x.id); }}>
            {x.label}{n ? <sup>{n}</sup> : null}</button>;
        })}
      </div>

      {!shown.length ? (
        <Empty icon={g === "active" ? "🧺" : "✓"} title={g === "active" ? "Пока нет активных объявлений" : "Здесь пусто"}
               text={g === "active" ? "Сфотографируйте работу и расскажите о ней — это займёт пару минут." : undefined}>
          {g === "active" && <button className="btn primary" onClick={() => nav.tab("new")}>＋ Подать объявление</button>}
        </Empty>
      ) : (
        <div className="my-list">
          {shown.map((l) => (
            <article key={l.id} className={`my-item${l.highlight ? " hl" : ""}`}>
              <div className="my-row" onClick={() => nav.open(l.id)}>
                {l.thumb ? <img src={l.thumb} alt="" /> : <div className="my-noimg" />}
                <div className="my-info">
                  <div className="title">{l.title}</div>
                  <div className="price">{price(l)}</div>
                  <div className="my-meta">
                    <StatusBadge s={l.status} label={l.status_ru} />
                    {l.status === "active" && <span className="hint">👁 {l.views}</span>}
                    {l.top && <span className="badge-s">📌 топ</span>}
                    {l.highlight && <span className="badge-s">✨ цвет</span>}
                  </div>
                </div>
              </div>
              {l.status === "rejected" && <div className="reason">Причина: {l.reject_reason || "не указана"}</div>}
              {l.status === "hidden" && <div className="reason">На объявление пожаловались покупатели — модератор перепроверяет его.</div>}
              {l.status === "pending" && <div className="hint pad">Модератор проверит в течение часа — ответ придёт в бот.</div>}
              <div className="my-actions">
                {l.status === "active" && <>
                  <button className="btn sm accent" onClick={() => setPromote(l)}>🚀 Поднять за {nav.meta.products[0].stars} ⭐</button>
                  <button className="btn sm ghost" onClick={() => setStatus(l, "sold", "Отметить как проданное? Объявление уйдёт из ленты.")}>Продано</button>
                  <button className="btn sm ghost" onClick={() => setStatus(l, "archived", "Снять с публикации? Вернуть можно в любой момент.")}>Снять</button>
                </>}
                {l.status === "rejected" && <>
                  <button className="btn sm accent" onClick={() => nav.edit(l.id)}>✎ Исправить и отправить</button>
                  <button className="btn sm ghost" onClick={() => remove(l)}>Удалить</button>
                </>}
                {(l.status === "sold" || l.status === "archived") && <>
                  <button className="btn sm" onClick={() => setStatus(l, "active")}>Вернуть в ленту</button>
                  <button className="btn sm ghost" onClick={() => remove(l)}>Удалить</button>
                </>}
              </div>
            </article>
          ))}
        </div>
      )}
      {promote && <Promote listing={promote} nav={nav} onClose={() => setPromote(null)} onPaid={() => { setPromote(null); load(); }} />}
    </div>
  );
}

export function Promote({ listing, nav, onClose, onPaid }: { listing: Full; nav: Nav; onClose: () => void; onPaid: () => void }) {
  const [sel, setSel] = useState(nav.meta.products[0].code);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const p = nav.meta.products.find((x) => x.code === sel)!;

  const active = (code: string) =>
    (code === "highlight" && listing.highlight_until) ? `уже до ${until(listing.highlight_until)}` :
    (code === "top" && listing.top_until) ? `уже до ${until(listing.top_until)}` : "";

  const pay = async () => {
    setBusy(true);
    try {
      const inv = await api<{ payment_id: number; invoice_link: string }>(`/listings/${listing.id}/promote`, { method: "POST", json: { product: sel } });
      const status = await payInvoice(inv.invoice_link);
      if (status === "paid") {
        // успешная оплата приходит боту отдельным апдейтом — ждём, пока он применит услугу
        for (let i = 0; i < 20; i++) {
          const st = await api<{ status: string }>(`/payments/${inv.payment_id}`);
          if (st.status === "paid") break;
          await new Promise((r) => setTimeout(r, 500));
        }
        toast(`Готово: «${p.title}» ✨`);
        onPaid();
      } else if (status === "failed") {
        toast("Оплата не прошла", "err");
      }
    } catch (e) {
      toast((e as Error).message, "err");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet title="Продвижение объявления" onClose={onClose}>
      <p className="hint">«{listing.title}» · оплата звёздами Telegram</p>
      <div className="products">
        {nav.meta.products.map((x) => (
          <label key={x.code} className={`product${sel === x.code ? " on" : ""}`}>
            <input type="radio" name="p" checked={sel === x.code} onChange={() => { haptic("select"); setSel(x.code); }} />
            <div className="p-main">
              <b>{x.code === "bump" ? "🚀" : x.code === "highlight" ? "✨" : "📌"} {x.title}</b>
              <span className="hint">{x.desc}</span>
              {active(x.code) && <span className="p-active">{active(x.code)} — продлим</span>}
            </div>
            <div className="p-price"><b>{x.stars} ⭐</b><span className="hint">≈ {Math.round(x.stars * STAR_RUB)} ₽</span></div>
          </label>
        ))}
      </div>
      <p className="hint small">Звёзды покупаются прямо в Telegram. Стоимость в рублях — ориентир, зависит от способа покупки звёзд.</p>
      <div className="sheet-actions">
        <button className="btn primary wide stars" disabled={busy} onClick={pay}>
          {busy ? "Ждём оплату…" : `Оплатить ${p.stars} ⭐`}
        </button>
      </div>
      <p className="hint small center">Звёзды спишутся только после подтверждения в окне оплаты Telegram</p>
    </Sheet>
  );
}

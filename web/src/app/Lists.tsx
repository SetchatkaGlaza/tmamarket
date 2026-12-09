import { useEffect, useState } from "react";
import type { Nav } from "./App";
import { api, type Card, type Sub } from "./api";
import { useFav } from "./Feed";
import { confirmAsk } from "./tg";
import { Empty, Grid, Sheet, Skeleton, useToast } from "./ui";
import { plural } from "./util";

export function Favorites({ nav }: { nav: Nav }) {
  const [items, setItems] = useState<Card[] | null>(null);
  const toast = useToast();
  const fav = useFav((f) => setItems((xs) => f(xs || [])));
  useEffect(() => {
    api<{ items: Card[] }>("/my/favorites").then((d) => setItems(d.items)).catch((e) => toast(e.message, "err"));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="page">
      <header className="page-head"><h2>Избранное</h2></header>
      {!items ? <Skeleton n={4} /> : items.length ? (
        <Grid items={items} onOpen={nav.open} onFav={fav} />
      ) : (
        <Empty icon="♡" title="Пока ничего" text="Нажимайте ♡ на понравившихся работах — они соберутся здесь.">
          <button className="btn" onClick={() => nav.tab("feed")}>Смотреть ленту</button>
        </Empty>
      )}
    </div>
  );
}

export function Subs({ nav }: { nav: Nav }) {
  const [items, setItems] = useState<Sub[] | null>(null);
  const [every, setEvery] = useState(15);
  const [add, setAdd] = useState(false);
  const toast = useToast();
  const load = () => api<{ items: Sub[]; every_min: number }>("/subscriptions")
    .then((d) => { setItems(d.items); setEvery(d.every_min); }).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const del = async (s: Sub) => {
    if (!(await confirmAsk(`Отписаться от ${s.title}?`))) return;
    await api(`/subscriptions/${s.id}`, { method: "DELETE" });
    toast("Подписка удалена");
    load();
  };

  return (
    <div className="page">
      <header className="page-head"><h2>Подписки на поиск</h2></header>
      <p className="hint pad">Раз в {every} минут проверяем новые объявления и присылаем подходящие в чат с ботом.</p>
      {!items ? <div className="fatal"><div className="spinner" /></div> : items.length ? (
        <div className="subs">
          {items.map((s) => (
            <div key={s.id} className="sub">
              <div><b>{s.title}</b>
                <span className="hint">{s.sent ? `прислали ${s.sent} ${plural(s.sent, "объявление", "объявления", "объявлений")}` : "новых пока не было"}</span></div>
              <button className="icon-btn" onClick={() => del(s)} aria-label="Удалить">✕</button>
            </div>
          ))}
        </div>
      ) : (
        <Empty icon="🔔" title="Нет подписок" text="Ищете что-то конкретное? Подпишитесь — бот напишет, как только мастер выложит подходящую работу." />
      )}
      <div className="pad"><button className="btn wide" onClick={() => setAdd(true)}>＋ Новая подписка</button></div>
      {add && <AddSub nav={nav} onClose={() => setAdd(false)} onDone={() => { setAdd(false); load(); }} />}
    </div>
  );
}

function AddSub({ nav, onClose, onDone }: { nav: Nav; onClose: () => void; onDone: () => void }) {
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [city, setCity] = useState("");
  const [max, setMax] = useState(0);
  const toast = useToast();
  const save = async () => {
    try {
      await api("/subscriptions", { method: "POST", json: { query: q, category, city, price_max: max } });
      toast("Подписка сохранена");
      onDone();
    } catch (e) { toast((e as Error).message, "err"); }
  };
  return (
    <Sheet title="Новая подписка" onClose={onClose}>
      <label className="fl">Что ищете</label>
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Например: кружево, валенки 38" maxLength={100} />
      <label className="fl">Категория</label>
      <select value={category} onChange={(e) => setCategory(e.target.value)}>
        <option value="">Любая</option>
        {nav.meta.categories.map((c) => <option key={c.slug} value={c.slug}>{c.emoji} {c.name}</option>)}
      </select>
      <div className="row2">
        <div><label className="fl">Город</label>
          <select value={city} onChange={(e) => setCity(e.target.value)}>
            <option value="">Любой</option>
            {nav.meta.cities.map((c) => <option key={c}>{c}</option>)}
          </select></div>
        <div><label className="fl">Цена до, ₽</label>
          <input inputMode="numeric" value={max || ""} onChange={(e) => setMax(Number(e.target.value.replace(/\D/g, "")) || 0)} placeholder="любая" /></div>
      </div>
      <div className="sheet-actions">
        <button className="btn primary wide" disabled={!q.trim() && !category && !city && !max} onClick={save}>Подписаться</button>
      </div>
    </Sheet>
  );
}

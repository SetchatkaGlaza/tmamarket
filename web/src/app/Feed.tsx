import { useEffect, useRef, useState } from "react";
import type { Nav } from "./App";
import { api, qs, type Card } from "./api";
import { haptic } from "./tg";
import { Empty, Grid, Sheet, Skeleton, useToast } from "./ui";
import { plural } from "./util";

type Filters = { q: string; category: string; city: string; price_min: number; price_max: number; availability: string; sort: string };
const EMPTY: Filters = { q: "", category: "", city: "", price_min: 0, price_max: 0, availability: "", sort: "new" };
type Page = { items: Card[]; total: number; next: number | null };

export function useFav(setItems: (f: (x: Card[]) => Card[]) => void) {
  const toast = useToast();
  return async (c: Card) => {
    haptic("light");
    setItems((xs) => xs.map((x) => (x.id === c.id ? { ...x, fav: !c.fav } : x)));
    try {
      await api(`/listings/${c.id}/favorite`, { method: c.fav ? "DELETE" : "POST" });
      if (!c.fav) toast("Добавлено в избранное");
    } catch (e) {
      setItems((xs) => xs.map((x) => (x.id === c.id ? { ...x, fav: c.fav } : x)));
      toast((e as Error).message, "err");
    }
  };
}

export function Feed({ nav }: { nav: Nav }) {
  const [f, setF] = useState<Filters>(() => {
    try { return { ...EMPTY, ...JSON.parse(sessionStorage.getItem("feed") || "{}") }; } catch { return EMPTY; }
  });
  const [qInput, setQInput] = useState(f.q);
  const [items, setItems] = useState<Card[]>([]);
  const [total, setTotal] = useState(0);
  const [next, setNext] = useState<number | null>(0);
  const [loading, setLoading] = useState(false);
  const [sheet, setSheet] = useState(false);
  const sentinel = useRef<HTMLDivElement>(null);
  const gen = useRef(0);
  const toast = useToast();
  const fav = useFav(setItems);

  useEffect(() => { sessionStorage.setItem("feed", JSON.stringify(f)); }, [f]);
  useEffect(() => {
    const t = setTimeout(() => setF((x) => (x.q === qInput.trim() ? x : { ...x, q: qInput.trim() })), 350);
    return () => clearTimeout(t);
  }, [qInput]);

  const load = async (offset: number) => {
    const my = ++gen.current;
    setLoading(true);
    try {
      const p = await api<Page>(`/listings?${qs({ ...f, offset, limit: 20 })}`);
      if (my !== gen.current) return;
      setItems((xs) => (offset ? [...xs, ...p.items] : p.items));
      setTotal(p.total);
      setNext(p.next);
    } catch (e) {
      toast((e as Error).message, "err");
    } finally {
      if (my === gen.current) setLoading(false);
    }
  };

  useEffect(() => { setItems([]); setNext(0); load(0); }, [f]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const el = sentinel.current;
    if (!el) return;
    const io = new IntersectionObserver((es) => {
      if (es[0].isIntersecting && !loading && next) load(next);
    }, { rootMargin: "600px" });
    io.observe(el);
    return () => io.disconnect();
  });

  const nFilters = [f.city, f.price_min, f.price_max, f.availability, f.sort !== "new" ? f.sort : ""].filter(Boolean).length;
  const canSubscribe = !!(f.q || f.category);

  const subscribe = async () => {
    try {
      await api("/subscriptions", { method: "POST", json: { query: f.q, category: f.category, city: f.city, price_max: f.price_max } });
      toast("Подписка сохранена — пришлём новые объявления в бот");
      nav.refreshMe();
    } catch (e) { toast((e as Error).message, "err"); }
  };

  return (
    <div className="page feed">
      <header className="feed-head">
        <div className="brand"><span className="logo-s">🧶</span> Кружево <small>доска мастеров</small></div>
        <div className="search">
          <input value={qInput} onChange={(e) => setQInput(e.target.value)} placeholder="Плед, кружка, валенки…"
                 enterKeyHint="search" aria-label="Поиск" />
          {qInput && <button className="clear" onClick={() => setQInput("")} aria-label="Очистить">✕</button>}
          <button className={`filt${nFilters ? " on" : ""}`} onClick={() => setSheet(true)} aria-label="Фильтры">
            ⚙{nFilters ? <span className="dot">{nFilters}</span> : null}
          </button>
        </div>
        <div className="chips">
          <button className={!f.category ? "on" : ""} onClick={() => setF({ ...f, category: "" })}>Все</button>
          {nav.meta.categories.map((c) => (
            <button key={c.slug} className={f.category === c.slug ? "on" : ""}
                    onClick={() => { haptic("select"); setF({ ...f, category: f.category === c.slug ? "" : c.slug }); }}>
              {c.emoji} {c.name}
            </button>
          ))}
        </div>
      </header>

      <div className="feed-info">
        <span>{loading && !items.length ? "Ищем…" : `${total} ${plural(total, "объявление", "объявления", "объявлений")}`}</span>
        {canSubscribe && <button className="link" onClick={subscribe}>🔔 Подписаться на поиск</button>}
      </div>

      {!items.length && loading ? <Skeleton /> : items.length ? (
        <Grid items={items} onOpen={nav.open} onFav={fav} />
      ) : (
        <Empty icon="🔎" title="Ничего не нашлось" text="Попробуйте другие слова или сбросьте фильтры.">
          {canSubscribe && <button className="btn" onClick={subscribe}>🔔 Сообщить, когда появится</button>}
          {(nFilters > 0 || f.category || f.q) && (
            <button className="btn ghost" onClick={() => { setQInput(""); setF(EMPTY); }}>Сбросить всё</button>
          )}
        </Empty>
      )}
      <div ref={sentinel} className="sentinel">{loading && items.length > 0 && <div className="spinner sm" />}</div>

      {sheet && <FilterSheet f={f} cities={nav.meta.cities} onClose={() => setSheet(false)}
                             onApply={(x) => { setF({ ...x, q: f.q, category: f.category }); setSheet(false); }} />}
    </div>
  );
}

function FilterSheet({ f, cities, onApply, onClose }: { f: Filters; cities: string[]; onApply: (f: Filters) => void; onClose: () => void }) {
  const [x, setX] = useState(f);
  const num = (v: string) => Math.max(0, Number(v.replace(/\D/g, "")) || 0);
  return (
    <Sheet title="Фильтры" onClose={onClose}>
      <label className="fl">Город</label>
      <div className="seg wrap">
        <button className={!x.city ? "on" : ""} onClick={() => setX({ ...x, city: "" })}>Все</button>
        {cities.map((c) => <button key={c} className={x.city === c ? "on" : ""} onClick={() => setX({ ...x, city: c })}>{c}</button>)}
      </div>
      <label className="fl">Цена, ₽</label>
      <div className="row2">
        <input inputMode="numeric" placeholder="от" value={x.price_min || ""} onChange={(e) => setX({ ...x, price_min: num(e.target.value) })} />
        <input inputMode="numeric" placeholder="до" value={x.price_max || ""} onChange={(e) => setX({ ...x, price_max: num(e.target.value) })} />
      </div>
      <label className="fl">Наличие</label>
      <div className="seg">
        {[["", "Любое"], ["ready", "Готовое"], ["order", "На заказ"]].map(([v, l]) => (
          <button key={v} className={x.availability === v ? "on" : ""} onClick={() => setX({ ...x, availability: v })}>{l}</button>
        ))}
      </div>
      <label className="fl">Сортировка</label>
      <div className="seg">
        {[["new", "Сначала новые"], ["price_asc", "Дешевле"], ["price_desc", "Дороже"]].map(([v, l]) => (
          <button key={v} className={x.sort === v ? "on" : ""} onClick={() => setX({ ...x, sort: v })}>{l}</button>
        ))}
      </div>
      <div className="sheet-actions">
        <button className="btn ghost" onClick={() => setX({ ...EMPTY, q: x.q, category: x.category })}>Сбросить</button>
        <button className="btn primary" onClick={() => onApply(x)}>Показать</button>
      </div>
    </Sheet>
  );
}

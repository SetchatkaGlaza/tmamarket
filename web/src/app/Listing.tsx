import { useEffect, useRef, useState } from "react";
import type { Nav } from "./App";
import { api, type Full } from "./api";
import { Promote, StatusBadge } from "./My";
import { haptic, openChat, tg } from "./tg";
import { BackButton, Grid, MainButton, Sheet, useToast } from "./ui";
import { ago, plural, price, until } from "./util";

export function ListingView({ id, nav }: { id: number; nav: Nav }) {
  const [l, setL] = useState<Full | null>(null);
  const [err, setErr] = useState("");
  const [idx, setIdx] = useState(0);
  const [report, setReport] = useState(false);
  const [promote, setPromote] = useState(() => new URLSearchParams(location.search).has("promote"));
  const [more, setMore] = useState(false);
  const gal = useRef<HTMLDivElement>(null);
  const toast = useToast();

  const load = () => api<Full>(`/listings/${id}`).then(setL).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { // ?promote=1 из кнопки бота срабатывает один раз
    if (location.search) history.replaceState(null, "", location.pathname + location.hash);
  }, []);

  const onScroll = () => {
    const g = gal.current;
    if (g) setIdx(Math.round(g.scrollLeft / g.clientWidth));
  };
  const toggleFav = async () => {
    if (!l) return;
    haptic("light");
    setL({ ...l, fav: !l.fav });
    try {
      await api(`/listings/${l.id}/favorite`, { method: l.fav ? "DELETE" : "POST" });
      toast(l.fav ? "Убрано из избранного" : "Добавлено в избранное");
    } catch (e) { setL({ ...l }); toast((e as Error).message, "err"); }
  };
  const share = () => {
    const link = `https://t.me/${nav.meta.bot_username}?start=l_${id}`;
    const url = `https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent(l?.title || "")}`;
    if (tg) tg.openTelegramLink(url); else window.open(url, "_blank");
  };

  if (err) return <div className="overlay"><BackButton onClick={nav.back} /><div className="fatal"><p>{err}</p></div></div>;
  if (!l) return <div className="overlay"><BackButton onClick={nav.back} /><div className="fatal"><div className="spinner" /></div></div>;

  const live = l.status === "active";
  const canWrite = !l.own && live && !!l.seller.username;

  return (
    <div className="overlay listing">
      <BackButton onClick={nav.back} />
      <div className="gallery-wrap">
        <div className="gallery" ref={gal} onScroll={onScroll}>
          {l.photos.map((p) => <img key={p.id} src={p.url} alt={l.title} style={{ aspectRatio: `${p.w}/${p.h}` }} />)}
        </div>
        {l.photos.length > 1 && (
          <div className="dots">{l.photos.map((p, i) => <i key={p.id} className={i === idx ? "on" : ""} />)}</div>
        )}
        <div className="gal-actions">
          <button className="round" onClick={share} aria-label="Поделиться">↗</button>
          {!l.own && <button className={`round${l.fav ? " on" : ""}`} onClick={toggleFav} aria-label="В избранное">{l.fav ? "♥" : "♡"}</button>}
        </div>
      </div>

      <div className="l-body">
        {l.own && (
          <div className={`own-box st-${l.status}`}>
            <div><StatusBadge s={l.status} label={l.status_ru} /> <span className="hint">· {l.views} {plural(l.views, "просмотр", "просмотра", "просмотров")}</span></div>
            {l.status === "rejected" && l.reject_reason && <p className="reason">Причина: {l.reject_reason}</p>}
            {l.status === "pending" && <p className="hint">Модератор проверит объявление — обычно в течение часа. Пришлём ответ в бот.</p>}
            {l.highlight_until && <p className="hint">✨ Выделено цветом до {until(l.highlight_until)}</p>}
            {l.top_until && <p className="hint">📌 В топе категории до {until(l.top_until)}</p>}
          </div>
        )}
        <div className="l-price">{price(l)}</div>
        <h1 className="l-title">{l.title}</h1>
        <div className="l-tags">
          <span>{l.category_ru}</span>
          <span>{l.availability === "order" ? "На заказ" : "Готовое изделие"}</span>
          <span>📍 {l.city}</span>
        </div>
        <p className="l-desc">{l.description}</p>
        <div className="l-deliv"><b>Получение:</b> {l.delivery_ru.join(" · ")}</div>
        <div className="l-dates hint">Опубликовано {ago(l.published_at || l.created_at)} · {l.views} {plural(l.views, "просмотр", "просмотра", "просмотров")}</div>

        <div className="seller">
          <div className="ava">{l.seller.name.slice(0, 1)}</div>
          <div className="s-info">
            <b>{l.seller.name}</b>
            <span className="hint">
              {l.seller.username ? `@${l.seller.username} · ` : ""}{l.seller.listings} {plural(l.seller.listings, "объявление", "объявления", "объявлений")} · на доске с {new Date(l.seller.since).toLocaleDateString("ru-RU", { month: "long", year: "numeric" })}
            </span>
          </div>
        </div>
        {!l.own && live && !l.seller.username && (
          <p className="hint warn-box">У мастера скрыт ник в Telegram — написать можно будет, когда он его откроет.</p>
        )}

        {l.own ? (
          <div className="own-actions">
            {live && <button className="btn" onClick={() => setPromote(true)}>🚀 Продвинуть</button>}
            {(l.status === "rejected" || l.status === "active") && <button className="btn ghost" onClick={() => nav.edit(l.id)}>✎ Редактировать</button>}
          </div>
        ) : (
          <button className="link danger" onClick={() => setReport(true)}>⚑ Пожаловаться</button>
        )}

        {l.more && l.more.length > 0 && (
          <section className="more">
            <h3>Ещё у мастера</h3>
            <Grid items={more ? l.more : l.more.slice(0, 4)} onOpen={nav.open} />
            {l.more.length > 4 && !more && <button className="btn ghost wide" onClick={() => setMore(true)}>Показать все</button>}
          </section>
        )}
      </div>

      {canWrite && <MainButton text="Написать мастеру" onClick={() => { haptic("light"); openChat(l.seller.username!); }} />}
      {l.own && live && !promote && <MainButton text="🚀 Продвинуть за ⭐" onClick={() => setPromote(true)} />}
      {report && <Report id={l.id} reasons={nav.meta.report_reasons} onClose={() => setReport(false)} />}
      {promote && live && l.own && <Promote listing={l} nav={nav} onClose={() => setPromote(false)} onPaid={() => { setPromote(false); load(); }} />}
    </div>
  );
}

function Report({ id, reasons, onClose }: { id: number; reasons: Record<string, string>; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const send = async () => {
    setBusy(true);
    try {
      await api(`/listings/${id}/report`, { method: "POST", json: { reason, comment } });
      toast("Спасибо! Модератор проверит объявление");
      onClose();
    } catch (e) { toast((e as Error).message, "err"); setBusy(false); }
  };
  return (
    <Sheet title="Что не так с объявлением?" onClose={onClose}>
      <div className="radio-list">
        {Object.entries(reasons).map(([k, v]) => (
          <label key={k} className={reason === k ? "on" : ""}>
            <input type="radio" name="r" checked={reason === k} onChange={() => setReason(k)} /> {v}
          </label>
        ))}
      </div>
      <textarea placeholder="Комментарий для модератора (необязательно)" value={comment} maxLength={500}
                onChange={(e) => setComment(e.target.value)} rows={3} />
      <div className="sheet-actions">
        <button className="btn primary wide" disabled={!reason || busy} onClick={send}>Отправить жалобу</button>
      </div>
    </Sheet>
  );
}

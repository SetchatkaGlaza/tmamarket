import { useCallback, useEffect, useRef, useState } from "react";
import { api, dt, priceOf, waited, type ModListing } from "./api";

const VERDICT = { approve: ["🟢", "можно публиковать"], review: ["🟡", "нужен взгляд человека"], reject: ["🔴", "скорее отклонить"] } as const;

export function Risk({ v }: { v: number }) {
  const c = v >= 70 ? "hi" : v >= 30 ? "mid" : "lo";
  return <span className={`risk ${c}`} title="Риск: сумма весов флагов и вердикта ИИ">{v}</span>;
}

export function Flags({ l }: { l: ModListing }) {
  return (
    <ul className="flags">
      {l.flags.map((f, i) => (
        <li key={i} className={f.level}>
          <span className="lvl">{f.level === "block" ? "стоп" : f.level === "warn" ? "внимание" : "инфо"}</span>{f.text}
        </li>
      ))}
      {!l.flags.length && <li className="ok">Правила не нашли нарушений</li>}
    </ul>
  );
}

const CHIP: Record<string, string> = {
  contacts: "контакты", stopword: "стоп-слово", brand: "бренд", caps: "капс", no_photo: "без фото",
  dup_photo: "дубль фото", dup_own: "повтор", banned: "бан", price_low: "низкая цена",
};

export function Queue({ onCount, focus }: { onCount: (n: number) => void; focus?: number }) {
  const [items, setItems] = useState<ModListing[] | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [cur, setCur] = useState(0);
  const [photo, setPhoto] = useState(0);
  const [reason, setReason] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  const load = useCallback(async (keep?: number) => {
    const d = await api<{ items: ModListing[]; reasons: Record<string, string> }>("/queue");
    setItems(d.items);
    setReasons(d.reasons);
    onCount(d.items.length);
    const idx = keep !== undefined ? d.items.findIndex((x) => x.id === keep) : -1;
    setCur((c) => (idx >= 0 ? idx : Math.min(c, Math.max(0, d.items.length - 1))));
  }, [onCount]);
  const curId = useRef<number | undefined>(focus);
  useEffect(() => {
    load(curId.current);
    const t = setInterval(() => load(curId.current), 8000);
    return () => clearInterval(t);
  }, [load]);

  const l = items?.[cur];
  curId.current = l?.id ?? curId.current;
  useEffect(() => { // подсказка причины — от правил и ИИ
    setPhoto(0); setComment("");
    if (!l) return;
    const fromFlag = l.flags.find((f) => f.level === "block" && f.reason)?.reason;
    const fromAi = l.ai?.verdict !== "approve" && l.ai?.reason !== "none" ? l.ai?.reason : "";
    setReason(fromFlag && reasons[fromFlag] ? fromFlag : fromAi && reasons[fromAi] ? fromAi : "");
  }, [l?.id, reasons]); // eslint-disable-line react-hooks/exhaustive-deps

  const decide = async (action: "approve" | "reject") => {
    if (!l || busy) return;
    if (action === "reject" && !reason) { setMsg("Выберите причину отказа — её увидит автор"); return; }
    setBusy(true);
    try {
      await api(`/listings/${l.id}/decision`, { method: "POST", json: { action, reason, comment } });
      setMsg(action === "approve" ? `#${l.id} опубликовано, автор получил уведомление в боте` : `#${l.id} отклонено: автору ушла причина`);
      await load();
    } catch (e) { setMsg((e as Error).message); }
    setBusy(false);
  };

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input,textarea,select")) return;
      if (e.key === "a" || e.key === "ф") decide("approve");
      else if (e.key === "r" || e.key === "к") decide("reject");
      else if (e.key === "j" || e.key === "ArrowDown" || e.key === "о") setCur((c) => Math.min(c + 1, (items?.length || 1) - 1));
      else if (e.key === "k" || e.key === "ArrowUp" || e.key === "л") setCur((c) => Math.max(c - 1, 0));
      else if (e.key === "ArrowRight") setPhoto((p) => Math.min(p + 1, (l?.photos.length || 1) - 1));
      else if (e.key === "ArrowLeft") setPhoto((p) => Math.max(p - 1, 0));
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });

  if (!items) return <div className="loading">Загружаем очередь…</div>;
  if (!items.length) return (
    <div className="empty-q"><div>✓</div><b>Очередь пуста</b><p>Новые объявления появятся здесь и в группе модераторов в Telegram.</p>{msg && <p className="note">{msg}</p>}</div>
  );

  return (
    <div className="queue">
      <aside className="q-list">
        <div className="q-list-head">{items.length} в очереди · по риску</div>
        {items.map((x, i) => (
          <button key={x.id} className={`q-item${i === cur ? " on" : ""}`} onClick={() => setCur(i)}>
            {x.thumb ? <img src={x.thumb} alt="" /> : <div className="noimg" />}
            <div className="q-item-main">
              <b>{x.title}</b>
              <span>{x.seller.name} · {waited(x.waiting_min || 0)}</span>
              <span className="q-chips">
                {[...new Map(x.flags.filter((f) => f.level !== "info").map((f) => [f.code, f])).values()].slice(0, 3).map((f) => <i key={f.code} className={f.level}>{CHIP[f.code] || f.code}</i>)}
                {x.ai && <i className={`ai ${x.ai.verdict}`}>ИИ</i>}
              </span>
            </div>
            <Risk v={x.risk} />
          </button>
        ))}
        <div className="kbd-help">Клавиши: <kbd>A</kbd> одобрить · <kbd>R</kbd> отклонить · <kbd>J</kbd>/<kbd>K</kbd> следующее/предыдущее · <kbd>←</kbd><kbd>→</kbd> фото</div>
      </aside>

      {l && (
        <section className="q-card">
          <div className="q-photos">
            <img className="q-big" src={l.photos[photo]?.url} alt="" />
            <div className="q-thumbs">
              {l.photos.map((p, i) => <img key={p.id} src={p.thumb} className={i === photo ? "on" : ""} onClick={() => setPhoto(i)} alt="" />)}
            </div>
            {l.similar && l.similar.length > 0 && (
              <div className="similar">
                <b>Похожие фото в других объявлениях</b>
                {l.similar.map((s) => (
                  <div key={s.id} className="sim">
                    {s.thumb && <img src={s.thumb} alt="" />}
                    <div><a href={`#listings/${s.id}`}>#{s.id} {s.title}</a><span>{s.author} · {s.status} · отличие pHash {s.distance} из 64</span></div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="q-info">
            <div className="q-top">
              <span className="muted">#{l.id} · {l.category_ru} · {l.city} · подано {dt(l.created_at)}</span>
              <Risk v={l.risk} />
            </div>
            <h2>{l.title}</h2>
            <div className="q-price">{priceOf(l)} <span className="muted">· {l.availability === "order" ? "на заказ" : "готовое"} · {l.delivery_ru.join(", ")}</span></div>
            <p className="q-desc">{l.description}</p>

            <div className="author">
              <div className="ava">{l.seller.name[0]}</div>
              <div>
                <b>{l.seller.name}</b> {l.seller.username ? <a href={`https://t.me/${l.seller.username}`} target="_blank" rel="noopener">@{l.seller.username}</a> : <span className="muted">ник скрыт</span>}
                <div className="muted">
                  {l.author_stats?.trusted ? "✓ проверенный · " : ""}одобрено {l.author_stats?.approved ?? 0} · отклонено {l.author_stats?.rejected ?? 0} · активных {l.author_stats?.active ?? 0}
                </div>
              </div>
            </div>

            <h4>Автопроверка</h4>
            <Flags l={l} />

            {l.ai && (
              <div className={`ai-box ${l.ai.verdict}`}>
                <div className="ai-head">
                  <b>{VERDICT[l.ai.verdict][0]} ИИ: {VERDICT[l.ai.verdict][1]}</b>
                  <span className="muted">{l.ai.model}{l.ai.twin ? " (двойник)" : ""}{l.ai.tokens ? ` · ${l.ai.tokens[0]}+${l.ai.tokens[1]} ток.` : ""}</span>
                </div>
                <p>{l.ai.summary}</p>
                {!l.ai.category_ok && l.ai.suggested_category && <p className="muted">Предлагает категорию: {l.ai.suggested_category}</p>}
                {l.ai.fixes?.length > 0 && <ul>{l.ai.fixes.map((f, i) => <li key={i}>{f}</li>)}</ul>}
                <p className="muted small">ИИ только сортирует очередь и подсказывает — решение принимает модератор.</p>
              </div>
            )}

            {l.reports && l.reports.length > 0 && (
              <div className="reports-box"><b>Жалобы ({l.reports.length})</b>
                {l.reports.map((r, i) => <div key={i}>⚑ {r.reason}{r.comment ? ` — «${r.comment}»` : ""}</div>)}
              </div>
            )}

            <div className="decide">
              <button className="btn approve" disabled={busy} onClick={() => decide("approve")}>✓ Одобрить <kbd>A</kbd></button>
              <div className="reject-group">
                <select value={reason} onChange={(e) => setReason(e.target.value)}>
                  <option value="">Причина отказа…</option>
                  {Object.entries(reasons).map(([k, v]) => <option key={k} value={k}>{v.split(":")[0]}</option>)}
                </select>
                <input placeholder="Комментарий автору (необязательно)" value={comment} onChange={(e) => setComment(e.target.value)} maxLength={300} />
                <button className="btn reject" disabled={busy} onClick={() => decide("reject")}>✕ Отклонить <kbd>R</kbd></button>
              </div>
              {reason && <p className="muted small">Автор увидит: «{reasons[reason]}{comment ? `. ${comment}` : ""}»</p>}
            </div>
            {msg && <p className="note">{msg}</p>}
          </div>
        </section>
      )}
    </div>
  );
}

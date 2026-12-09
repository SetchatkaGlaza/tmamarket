import { Fragment, useEffect, useState } from "react";
import { api, dt, num, priceOf, rub, type ModListing } from "./api";
import { Flags, Risk } from "./Queue";

function useLoad<T>(path: string, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState("");
  const reload = () => api<T>(path).then(setData).catch((e) => setErr(e.message));
  useEffect(() => { reload(); }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return { data, err, reload };
}

/* ---------------- жалобы */
type RepGroup = { listing: ModListing; reports: { id: number; reason: string; code: string; comment: string; from: string; at: string }[] };
export function Reports({ reasons }: { reasons: Record<string, string> }) {
  const { data, reload } = useLoad<{ items: RepGroup[] }>("/reports");
  const [why, setWhy] = useState<Record<number, string>>({});
  const act = async (lid: number, action: string) => {
    await api(`/reports/listing/${lid}`, { method: "POST", json: { action, reason: why[lid] || "other" } });
    reload();
  };
  if (!data) return <div className="loading">Загружаем…</div>;
  if (!data.items.length) return <div className="empty-q"><div>✓</div><b>Открытых жалоб нет</b></div>;
  return (
    <div className="page-list">
      <p className="muted">Объявление автоматически снимается на перепроверку после нескольких жалоб (порог — в «Правилах»).</p>
      {data.items.map((g) => (
        <div key={g.listing.id} className="rep-card">
          {g.listing.thumb && <img src={g.listing.thumb} alt="" />}
          <div className="rep-main">
            <div className="q-top"><b>#{g.listing.id} {g.listing.title}</b><span className={`st st-${g.listing.status}`}>{g.listing.status_ru}</span></div>
            <div className="muted">{g.listing.seller.name} · {priceOf(g.listing)} · {g.listing.city}</div>
            <ul className="rep-list">
              {g.reports.map((r) => <li key={r.id}><b>{r.reason}</b>{r.comment ? ` — «${r.comment}»` : ""} <span className="muted">· {r.from}, {dt(r.at)}</span></li>)}
            </ul>
            <div className="rep-actions">
              <button className="btn ghost" onClick={() => act(g.listing.id, "dismiss")}>Жалобы необоснованны</button>
              <select value={why[g.listing.id] || ""} onChange={(e) => setWhy({ ...why, [g.listing.id]: e.target.value })}>
                <option value="">Причина снятия…</option>
                {Object.entries(reasons).map(([k, v]) => <option key={k} value={k}>{v.split(":")[0]}</option>)}
              </select>
              <button className="btn reject" disabled={!why[g.listing.id]} onClick={() => act(g.listing.id, "hide")}>Снять объявление</button>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

/* ---------------- все объявления */
export function Listings({ focus }: { focus?: number }) {
  const [q, setQ] = useState(focus ? String(focus) : "");
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState(q);
  const { data } = useLoad<{ items: ModListing[]; total: number; by_status: Record<string, number> }>(
    `/listings?q=${encodeURIComponent(query)}&status=${status}`, [query, status]);
  const [open, setOpen] = useState<number | null>(focus ?? null);
  useEffect(() => { const t = setTimeout(() => setQuery(q), 300); return () => clearTimeout(t); }, [q]);
  const ST = [["", "Все"], ["active", "Активные"], ["pending", "На модерации"], ["hidden", "Сняты по жалобам"], ["rejected", "Отклонённые"], ["sold", "Проданы"], ["archived", "Архив"]];
  return (
    <div className="page-list">
      <div className="toolbar">
        <input placeholder="Поиск по тексту или номер объявления" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="seg">
          {ST.map(([v, l]) => <button key={v} className={status === v ? "on" : ""} onClick={() => setStatus(v)}>{l}{v && data?.by_status[v] ? ` ${data.by_status[v]}` : ""}</button>)}
        </div>
      </div>
      {!data ? <div className="loading">…</div> : (
        <table className="tbl">
          <thead><tr><th /><th>Объявление</th><th>Автор</th><th>Цена</th><th>Статус</th><th>Риск</th><th>Просмотры</th><th>Подано</th></tr></thead>
          <tbody>
            {data.items.map((l) => (
              <Fragment key={l.id}>
                <tr className="clk" onClick={() => setOpen(open === l.id ? null : l.id)}>
                  <td>{l.thumb && <img className="tthumb" src={l.thumb} alt="" />}</td>
                  <td><b>#{l.id}</b> {l.title}<div className="muted">{l.category_ru} · {l.city}{l.highlight ? " · ✨" : ""}{l.top ? " · 📌" : ""}</div></td>
                  <td>{l.seller.name}</td><td>{priceOf(l)}</td>
                  <td><span className={`st st-${l.status}`}>{l.status_ru}</span></td>
                  <td><Risk v={l.risk} /></td><td>{l.views}</td><td>{dt(l.created_at)}</td>
                </tr>
                {open === l.id && (
                  <tr className="detail"><td colSpan={8}>
                    <div className="det">
                      <div className="det-ph">{l.photos.map((p) => <img key={p.id} src={p.thumb} alt="" />)}</div>
                      <div><p>{l.description}</p>{l.reject_reason && <p className="reason">Отказ: {l.reject_reason}</p>}<Flags l={l} />{l.ai && <p className="muted">ИИ: {l.ai.summary}</p>}</div>
                    </div>
                  </td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

/* ---------------- пользователи */
type U = { id: number; name: string; username: string | null; city: string; banned: boolean; ban_reason: string; listings: number;
  approved: number; rejected: number; active: number; trusted: boolean; created_at: string; last_seen_at: string };
export function Users() {
  const [q, setQ] = useState("");
  const [banned, setBanned] = useState(false);
  const { data, reload } = useLoad<{ items: U[] }>(`/users?q=${encodeURIComponent(q)}&banned=${banned}`, [q, banned]);
  const ban = async (u: U) => {
    const reason = prompt(`Причина блокировки ${u.name}:`, "мошенничество");
    if (reason === null) return;
    await api(`/users/${u.id}/ban`, { method: "POST", json: { reason, hide_listings: true } });
    reload();
  };
  const unban = async (u: U) => { await api(`/users/${u.id}/unban`, { method: "POST" }); reload(); };
  return (
    <div className="page-list">
      <div className="toolbar">
        <input placeholder="Имя или @ник" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="chk"><input type="checkbox" checked={banned} onChange={(e) => setBanned(e.target.checked)} /> только заблокированные</label>
      </div>
      {data && (
        <table className="tbl">
          <thead><tr><th>Пользователь</th><th>Город</th><th>Объявлений</th><th>Одобрено / отклонено</th><th>Статус</th><th>Был</th><th /></tr></thead>
          <tbody>{data.items.map((u) => (
            <tr key={u.id}>
              <td><b>{u.name}</b> <span className="muted">{u.username ? `@${u.username}` : "без ника"} · id {u.id}</span></td>
              <td>{u.city}</td><td>{u.listings} <span className="muted">(акт. {u.active})</span></td>
              <td>{u.approved} / {u.rejected}</td>
              <td>{u.banned ? <span className="st st-rejected" title={u.ban_reason}>заблокирован</span> : u.trusted ? <span className="st st-active">проверенный</span> : <span className="st">новый</span>}</td>
              <td>{dt(u.last_seen_at)}</td>
              <td>{u.banned ? <button className="btn sm ghost" onClick={() => unban(u)}>Разблокировать</button> : <button className="btn sm reject" onClick={() => ban(u)}>Заблокировать</button>}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}

/* ---------------- платежи */
type Pay = { id: number; product: string; product_ru: string; stars: number; rub: number; status: string; charge_id: string | null;
  listing_id: number; listing: string; user: string; created_at: string; paid_at: string | null };
export function Payments() {
  const { data, reload } = useLoad<{ items: Pay[]; star_rub: number }>("/payments");
  const [msg, setMsg] = useState("");
  const refund = async (p: Pay) => {
    if (!confirm(`Вернуть ${p.stars} ⭐ пользователю ${p.user}? Услуга отключится.`)) return;
    try { await api(`/payments/${p.id}/refund`, { method: "POST" }); setMsg(`Платёж #${p.id}: звёзды возвращены через refundStarPayment`); }
    catch (e) { setMsg((e as Error).message); }
    reload();
  };
  if (!data) return <div className="loading">…</div>;
  const paid = data.items.filter((p) => p.status === "paid");
  const sum = paid.reduce((a, p) => a + p.stars, 0);
  return (
    <div className="page-list">
      <div className="kpis">
        <div><b>{num(sum)} ⭐</b><span>оплачено</span></div>
        <div><b>≈ {rub(Math.round(sum * data.star_rub))}</b><span>к выводу владельцу (≈{data.star_rub} ₽ за ⭐)</span></div>
        <div><b>{paid.length}</b><span>платежей</span></div>
        <div><b>{data.items.filter((p) => p.status === "refunded").length}</b><span>возвратов</span></div>
      </div>
      {msg && <p className="note">{msg}</p>}
      <table className="tbl">
        <thead><tr><th>#</th><th>Услуга</th><th>Объявление</th><th>Покупатель</th><th>Сумма</th><th>Статус</th><th>Оплачен</th><th>charge_id</th><th /></tr></thead>
        <tbody>{data.items.map((p) => (
          <tr key={p.id}>
            <td>{p.id}</td><td>{p.product_ru}</td><td>#{p.listing_id} {p.listing}</td><td>{p.user}</td>
            <td><b>{p.stars} ⭐</b> <span className="muted">≈{rub(p.rub)}</span></td>
            <td><span className={`st st-${p.status === "paid" ? "active" : p.status === "refunded" ? "sold" : "pending"}`}>{({ paid: "оплачен", refunded: "возврат", created: "создан", failed: "ошибка" } as Record<string, string>)[p.status] || p.status}</span></td>
            <td>{dt(p.paid_at)}</td><td className="mono">{p.charge_id ? p.charge_id.slice(0, 16) + "…" : "—"}</td>
            <td>{p.status === "paid" && <button className="btn sm ghost" onClick={() => refund(p)}>Вернуть ⭐</button>}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

/* ---------------- журнал */
const ACT: Record<string, string> = {
  submitted: "подано", approved: "одобрено", rejected: "отклонено", auto_published: "автопубликация", hidden: "снято по жалобам",
  sold: "продано", archived: "в архив", active: "возвращено", refund: "возврат звёзд", paid: "оплата", ban: "блокировка",
  unban: "разблокировка", settings: "правила", reports_dismissed: "жалобы отклонены", reported: "жалоба",
  promo_bump: "⭐ поднятие", promo_highlight: "⭐ выделение", promo_top: "⭐ топ категории", recheck: "перепроверка",
};
export function Log() {
  const { data } = useLoad<{ items: { id: number; listing_id: number | null; listing: string; actor: string; action: string; reason: string; at: string }[] }>("/log?limit=200");
  if (!data) return <div className="loading">…</div>;
  return (
    <div className="page-list">
      <table className="tbl">
        <thead><tr><th>Когда</th><th>Кто</th><th>Действие</th><th>Объявление</th><th>Подробности</th></tr></thead>
        <tbody>{data.items.map((r) => (
          <tr key={r.id}><td>{dt(r.at)}</td><td>{r.actor}</td><td><span className={`act act-${r.action}`}>{ACT[r.action] || r.action}</span></td>
            <td>{r.listing_id ? `#${r.listing_id} ${r.listing}` : "—"}</td><td className="muted">{r.reason}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}

/* ---------------- статистика */
type Stats = {
  by_status: Record<string, number>; by_category: Record<string, number>; users: number; masters: number; favorites: number;
  subscriptions: number; views: number; queue: number; open_reports: number;
  moderation: { decisions: number; auto: number; approved: number; rejected: number; median_wait_min: number | null; ai_agree: number | null; ai_total: number };
  revenue: { stars: number; rub: number; payments: number; by_product: Record<string, number>; star_rub: number };
  llm: { checks: number; tokens_in: number; tokens_out: number };
  daily: { day: string; submitted: number; approved: number; rejected: number; stars: number }[];
};
export function StatsPage() {
  const { data } = useLoad<Stats>("/stats");
  if (!data) return <div className="loading">…</div>;
  const m = data.moderation;
  const maxD = Math.max(1, ...data.daily.map((d) => d.submitted + d.approved));
  const maxS = Math.max(1, ...data.daily.map((d) => d.stars));
  const maxC = Math.max(1, ...Object.values(data.by_category));
  return (
    <div className="page-list stats">
      <div className="kpis">
        <div><b>{data.by_status.active || 0}</b><span>активных объявлений</span></div>
        <div><b>{data.masters}</b><span>мастеров · {data.users} пользователей</span></div>
        <div><b>{num(data.views)}</b><span>просмотров</span></div>
        <div><b>{data.revenue.stars} ⭐</b><span>за 30 дней · ≈{rub(data.revenue.rub)}</span></div>
        <div><b>{m.median_wait_min ?? "—"} мин</b><span>медиана ожидания модерации</span></div>
        <div><b>{m.ai_agree ?? "—"}%</b><span>ИИ совпал с модератором ({m.ai_total} решений)</span></div>
      </div>
      <div className="charts">
        <div className="chart">
          <b>Подано и рассмотрено за 14 дней</b>
          <div className="bars">
            {data.daily.map((d) => (
              <div key={d.day} className="bar-col" title={`${d.day}: подано ${d.submitted}, одобрено ${d.approved}, отклонено ${d.rejected}`}>
                <div className="bar-stack">
                  <i className="b-sub" style={{ height: `${(d.submitted / maxD) * 100}%` }} />
                  <i className="b-ok" style={{ height: `${(d.approved / maxD) * 100}%` }} />
                  <i className="b-no" style={{ height: `${(d.rejected / maxD) * 100}%` }} />
                </div>
                <span>{d.day.slice(8)}</span>
              </div>
            ))}
          </div>
          <div className="legend"><i className="b-sub" />подано <i className="b-ok" />одобрено <i className="b-no" />отклонено</div>
        </div>
        <div className="chart">
          <b>Выручка, ⭐ в день</b>
          <div className="bars">
            {data.daily.map((d) => (
              <div key={d.day} className="bar-col" title={`${d.day}: ${d.stars} ⭐`}>
                <div className="bar-stack"><i className="b-star" style={{ height: `${(d.stars / maxS) * 100}%` }} /></div>
                <span>{d.day.slice(8)}</span>
              </div>
            ))}
          </div>
          <div className="legend">{Object.entries(data.revenue.by_product).map(([k, v]) => <span key={k}>{k}: {v}</span>)}</div>
        </div>
        <div className="chart">
          <b>Активные по категориям</b>
          <div className="hbars">
            {Object.entries(data.by_category).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
              <div key={k}><span>{k}</span><i style={{ width: `${(v / maxC) * 100}%` }} /><b>{v}</b></div>
            ))}
          </div>
        </div>
        <div className="chart">
          <b>Модерация</b>
          <ul className="mod-sum">
            <li>Решений: <b>{m.decisions}</b></li>
            <li>Автопубликация проверенных: <b>{m.auto}</b></li>
            <li>Одобрено модератором: <b>{m.approved}</b></li>
            <li>Отклонено: <b>{m.rejected}</b></li>
            <li>Сейчас в очереди: <b>{data.queue}</b> · жалоб: <b>{data.open_reports}</b></li>
            <li>ИИ-проверок: <b>{data.llm.checks}</b> · токены {num(data.llm.tokens_in)} + {num(data.llm.tokens_out)}</li>
            <li>Избранное: <b>{data.favorites}</b> · подписок на поиск: <b>{data.subscriptions}</b></li>
          </ul>
        </div>
      </div>
    </div>
  );
}

/* ---------------- правила */
type Rules = { auto_publish_trusted: boolean; trusted_after: number; reports_to_hide: number; ai_enabled?: boolean };
type SW = { word: string; level: string; reason: string; note: string };
export function SettingsPage() {
  const { data, reload } = useLoad<{ rules: Rules; prices: Record<string, number>; stopwords: SW[]; reasons: Record<string, string>; moderators: number[] }>("/settings");
  const [rules, setRules] = useState<Rules | null>(null);
  const [prices, setPrices] = useState<Record<string, number>>({});
  const [words, setWords] = useState<SW[]>([]);
  const [msg, setMsg] = useState("");
  useEffect(() => { if (data) { setRules(data.rules); setPrices(data.prices); setWords(data.stopwords); } }, [data]);
  if (!data || !rules) return <div className="loading">…</div>;
  const save = async () => {
    try { await api("/settings", { method: "PUT", json: { rules, prices, stopwords: words } }); setMsg("Сохранено — действует для новых объявлений"); reload(); }
    catch (e) { setMsg((e as Error).message); }
  };
  const PN: Record<string, string> = { bump: "🚀 Поднять в ленте", highlight: "✨ Выделить цветом (7 дней)", top: "📌 Топ категории (3 дня)" };
  return (
    <div className="page-list settings">
      <div className="set-grid">
        <div className="set-card">
          <b>Публикация</b>
          <label className="chk"><input type="checkbox" checked={rules.auto_publish_trusted} onChange={(e) => setRules({ ...rules, auto_publish_trusted: e.target.checked })} />
            Публиковать без очереди объявления проверенных мастеров, если проверки чистые</label>
          <label>Проверенный мастер — после <input type="number" min={1} value={rules.trusted_after} onChange={(e) => setRules({ ...rules, trusted_after: Number(e.target.value) })} /> одобренных объявлений без отказов</label>
          <label>Снимать на перепроверку после <input type="number" min={1} value={rules.reports_to_hide} onChange={(e) => setRules({ ...rules, reports_to_hide: Number(e.target.value) })} /> жалоб</label>
          <p className="muted small">Модераторы в Telegram: {data.moderators.join(", ") || "не заданы (MODERATOR_IDS)"}</p>
        </div>
        <div className="set-card">
          <b>Цены продвижения, ⭐</b>
          {Object.entries(prices).map(([k, v]) => (
            <label key={k}>{PN[k] || k} <input type="number" min={1} max={10000} value={v} onChange={(e) => setPrices({ ...prices, [k]: Number(e.target.value) })} />
              <span className="muted"> ≈ {rub(Math.round(v * 1.7))} для покупателя</span></label>
          ))}
          <p className="muted small">Владелец получает ≈1,1 ₽ за звезду при выводе через Fragment (минимум 1000 ⭐, холд до 21 дня).</p>
        </div>
      </div>
      <div className="set-card">
        <b>Стоп-слова</b>
        <p className="muted small">Сравниваются основы слов (стеммер Snowball): «реплика», «реплики», «реплику» — одно слово. «Стоп» поднимает риск и подсказывает причину отказа, «внимание» — только помечает.</p>
        <table className="tbl sw">
          <thead><tr><th>Слово или фраза</th><th>Уровень</th><th>Причина отказа</th><th>Пояснение модератору</th><th /></tr></thead>
          <tbody>
            {words.map((w, i) => (
              <tr key={i}>
                <td><input value={w.word} onChange={(e) => setWords(words.map((x, j) => (j === i ? { ...x, word: e.target.value } : x)))} /></td>
                <td><select value={w.level} onChange={(e) => setWords(words.map((x, j) => (j === i ? { ...x, level: e.target.value } : x)))}>
                  <option value="block">стоп</option><option value="warn">внимание</option></select></td>
                <td><select value={w.reason} onChange={(e) => setWords(words.map((x, j) => (j === i ? { ...x, reason: e.target.value } : x)))}>
                  {[...Object.keys(data.reasons), "fraud"].map((k) => <option key={k} value={k}>{k === "fraud" ? "мошенничество" : data.reasons[k].split(":")[0]}</option>)}</select></td>
                <td><input value={w.note} onChange={(e) => setWords(words.map((x, j) => (j === i ? { ...x, note: e.target.value } : x)))} /></td>
                <td><button className="btn sm ghost" onClick={() => setWords(words.filter((_, j) => j !== i))}>✕</button></td>
              </tr>
            ))}
          </tbody>
        </table>
        <button className="btn ghost" onClick={() => setWords([...words, { word: "", level: "warn", reason: "other", note: "" }])}>＋ Добавить</button>
      </div>
      <div className="save-bar"><button className="btn approve" onClick={save}>Сохранить правила</button>{msg && <span className="note">{msg}</span>}</div>
    </div>
  );
}

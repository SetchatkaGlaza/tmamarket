import { useCallback, useEffect, useState } from "react";
import { api, ApiError, auth } from "./api";
import { Listings, Log, Payments, Reports, SettingsPage, StatsPage, Users } from "./Pages";
import { Queue } from "./Queue";

type Me = { name: string; demo: boolean; token_required: boolean; twins: Record<string, boolean>; llm_model: string };
const NAV = [
  ["queue", "Очередь", "🗂"], ["reports", "Жалобы", "⚑"], ["listings", "Объявления", "▤"], ["users", "Пользователи", "👤"],
  ["payments", "Платежи ⭐", "💳"], ["stats", "Статистика", "📈"], ["log", "Журнал", "🕑"], ["settings", "Правила", "⚙"],
] as const;
type Page = (typeof NAV)[number][0];

function route(): { page: Page; id?: number } {
  const [p, id] = location.hash.replace(/^#/, "").split("/");
  const page = (NAV.find((n) => n[0] === p)?.[0] || "queue") as Page;
  return { page, id: id ? Number(id) : undefined };
}

export function Admin() {
  const [me, setMe] = useState<Me | null>(null);
  const [need, setNeed] = useState("");
  const [r, setR] = useState(route());
  const [queueN, setQueueN] = useState<number | null>(null);
  const [repN, setRepN] = useState(0);
  const [reasons, setReasons] = useState<Record<string, string>>({});

  const boot = useCallback(() => {
    api<Me>("/me").then((m) => { setMe(m); setNeed(""); }).catch((e: ApiError) => setNeed(e.status === 401 ? "token" : e.message));
  }, []);
  useEffect(() => { boot(); }, [boot]);
  useEffect(() => {
    const h = () => setR(route());
    window.addEventListener("hashchange", h);
    return () => window.removeEventListener("hashchange", h);
  }, []);
  useEffect(() => {
    if (!me) return;
    const tick = () => {
      api<{ items: unknown[] }>("/reports").then((d) => setRepN(d.items.length)).catch(() => {});
      api<{ items: unknown[]; reasons: Record<string, string> }>("/queue").then((d) => { setQueueN(d.items.length); setReasons(d.reasons); }).catch(() => {});
    };
    tick();
    const t = setInterval(tick, 15000);
    return () => clearInterval(t);
  }, [me]);
  const onCount = useCallback((n: number) => setQueueN(n), []);

  if (need === "token") return <Login onDone={boot} />;
  if (need) return <div className="center-msg">{need}</div>;
  if (!me) return <div className="center-msg">…</div>;

  return (
    <div className="admin">
      <nav className="side">
        <div className="side-brand">🧶 <b>Кружево</b><span>модерация</span></div>
        {NAV.map(([id, label, ic]) => (
          <a key={id} href={`#${id}`} className={r.page === id ? "on" : ""}>
            <span className="nic">{ic}</span>{label}
            {id === "queue" && queueN ? <em>{queueN}</em> : null}
            {id === "reports" && repN ? <em className="warn">{repN}</em> : null}
          </a>
        ))}
        <div className="side-foot">
          <div>{me.name}</div>
          <div className="twins-st">
            {Object.entries(me.twins).map(([k, v]) => <span key={k} className={v ? "twin" : "live"} title={v ? "двойник" : "настоящий сервис"}>{k === "telegram" ? "Telegram" : k === "s3" ? "S3" : "ИИ"}: {v ? "двойник" : "боевой"}</span>)}
          </div>
          {me.token_required && <button className="link" onClick={() => { auth.clear(); boot(); }}>Выйти</button>}
          {me.demo && <a className="link" href="/">← к эмулятору Telegram</a>}
        </div>
      </nav>
      <main className="content">
        <header className="content-head"><h1>{NAV.find((n) => n[0] === r.page)?.[1]}</h1></header>
        {r.page === "queue" && <Queue key={r.id} focus={r.id} onCount={onCount} />}
        {r.page === "reports" && <Reports reasons={reasons} />}
        {r.page === "listings" && <Listings key={r.id} focus={r.id} />}
        {r.page === "users" && <Users />}
        {r.page === "payments" && <Payments />}
        {r.page === "stats" && <StatsPage />}
        {r.page === "log" && <Log />}
        {r.page === "settings" && <SettingsPage />}
      </main>
    </div>
  );
}

function Login({ onDone }: { onDone: () => void }) {
  const [t, setT] = useState("");
  return (
    <form className="login" onSubmit={(e) => { e.preventDefault(); auth.set(t.trim()); onDone(); }}>
      <div className="side-brand big">🧶 <b>Кружево</b><span>вход для модератора</span></div>
      <input type="password" placeholder="ADMIN_TOKEN" value={t} onChange={(e) => setT(e.target.value)} autoFocus />
      <button className="btn approve" disabled={!t.trim()}>Войти</button>
    </form>
  );
}

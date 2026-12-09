import { useCallback, useEffect, useState } from "react";
import { api, type Me, type Meta } from "./api";
import { Feed } from "./Feed";
import { Favorites, Subs } from "./Lists";
import { ListingView } from "./Listing";
import { My } from "./My";
import { haptic, inTelegram, tg } from "./tg";
import { ToastHost } from "./ui";
import { Wizard } from "./Wizard";

export type Tab = "feed" | "fav" | "new" | "my" | "subs";
export type Screen = { kind: "listing"; id: number } | { kind: "edit"; id: number };
export type Nav = {
  open: (id: number) => void;
  edit: (id: number) => void;
  back: () => void;
  tab: (t: Tab) => void;
  meta: Meta;
  me: Me;
  refreshMe: () => void;
};

const TABS: { id: Tab; icon: string; label: string }[] = [
  { id: "feed", icon: "⌂", label: "Лента" },
  { id: "fav", icon: "♡", label: "Избранное" },
  { id: "new", icon: "＋", label: "Подать" },
  { id: "my", icon: "▤", label: "Мои" },
  { id: "subs", icon: "🔔", label: "Подписки" },
];

export function App() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [err, setErr] = useState("");
  const [tab, setTab] = useState<Tab>("feed");
  const [stack, setStack] = useState<Screen[]>([]);
  const [feedKey, setFeedKey] = useState(0);

  const refreshMe = useCallback(() => { api<Me>("/me").then(setMe).catch(() => {}); }, []);

  useEffect(() => {
    tg?.ready();
    tg?.expand();
    if (!inTelegram) {
      setErr("Откройте доску из Telegram — кнопкой «Доска» в боте. Для демо есть эмулятор Telegram на главной странице.");
      return;
    }
    Promise.all([api<Meta>("/meta"), api<Me>("/me")])
      .then(([m, u]) => { setMeta(m); setMe(u); })
      .catch((e) => setErr(e.message));
    // диплинки: start_param (t.me/bot?startapp=l_5) и путь web_app-кнопок бота (/app/l/5, /app/edit/5, /app/new, /app/my)
    const sp = tg?.initDataUnsafe.start_param || "";
    const path = location.pathname.replace(/^\/app\/?/, "");
    const [kind, id] = path.split("/");
    if (sp.startsWith("l_")) setStack([{ kind: "listing", id: Number(sp.slice(2)) }]);
    else if (kind === "l" && id) setStack([{ kind: "listing", id: Number(id) }]);
    else if (kind === "edit" && id) { setTab("my"); setStack([{ kind: "edit", id: Number(id) }]); }
    else if (sp === "new" || kind === "new") setTab("new");
    else if (sp === "my" || kind === "my") setTab("my");
  }, []);

  if (err) return <div className="fatal"><div className="logo">🧶</div><p>{err}</p></div>;
  if (!meta || !me) return <div className="fatal"><div className="spinner" /></div>;

  const nav: Nav = {
    open: (id) => setStack((s) => [...s, { kind: "listing", id }]),
    edit: (id) => setStack((s) => [...s, { kind: "edit", id }]),
    back: () => setStack((s) => s.slice(0, -1)),
    tab: (t) => { setStack([]); setTab(t); },
    meta, me, refreshMe,
  };
  const top = stack[stack.length - 1];

  return (
    <ToastHost>
      <div className={`screen${top ? " hidden" : ""}`}>
        {tab === "feed" && <Feed key={feedKey} nav={nav} />}
        {tab === "fav" && <Favorites nav={nav} />}
        {tab === "new" && <Wizard nav={nav} onDone={() => { setFeedKey((k) => k + 1); nav.tab("my"); }} />}
        {tab === "my" && <My nav={nav} />}
        {tab === "subs" && <Subs nav={nav} />}
      </div>
      {top?.kind === "listing" && <ListingView key={`l${top.id}${stack.length}`} id={top.id} nav={nav} />}
      {top?.kind === "edit" && (
        <Wizard key={`e${top.id}`} nav={nav} editId={top.id} onDone={() => { setStack([]); setTab("my"); }} />
      )}
      {!top && tab !== "new" && (
        <nav className="tabbar">
          {TABS.map((t) => (
            <button key={t.id} className={`${tab === t.id ? "on" : ""}${t.id === "new" ? " plus" : ""}`}
                    onClick={() => { haptic("select"); nav.tab(t.id); }}>
              <span className="ti">{t.icon}</span>
              <span className="tl">{t.label}</span>
            </button>
          ))}
        </nav>
      )}
    </ToastHost>
  );
}

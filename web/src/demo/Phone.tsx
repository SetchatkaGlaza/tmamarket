import { useCallback, useEffect, useRef, useState } from "react";
import { safeHtml } from "./html";

export type Persona = { id: number; first_name: string; last_name: string; username: string; role: string; hint: string; stars: number };
type Btn = { text: string; callback_data?: string; url?: string; web_app?: { url: string } };
type Msg = {
  message_id: number; date: number; from?: { id: number; is_bot: boolean; first_name: string }; chat: { id: number };
  text?: string; caption?: string; photo?: { url?: string }[]; reply_markup?: { inline_keyboard?: Btn[][] };
  successful_payment?: { total_amount: number }; refunded_payment?: { total_amount: number }; edited?: boolean;
};
type Chat = { chat: { id: number; type: string; title?: string; first_name?: string }; messages: Msg[] };
type State = { chats: Chat[]; stars: number; toasts: { text: string; at: number; alert?: boolean }[]; now: number };
type MainBtn = { is_visible: boolean; is_active: boolean; text: string; color?: string; text_color?: string; is_progress_visible?: boolean };
type Invoice = { slug: string; title: string; description: string; total_amount: number; status: string; photo_url?: string };
type Popup = { title?: string; message: string; buttons: { id: string; type: string; text?: string }[] };

const THEMES = {
  light: {
    bg_color: "#ffffff", secondary_bg_color: "#f4efe8", text_color: "#2b2420", hint_color: "#8f857b", link_color: "#b5452f",
    button_color: "#b5452f", button_text_color: "#ffffff", header_bg_color: "#ffffff", accent_text_color: "#b5452f",
    section_bg_color: "#ffffff", section_header_text_color: "#b5452f", subtitle_text_color: "#7d736a",
    destructive_text_color: "#d14b3d", bottom_bar_bg_color: "#ffffff",
  },
  dark: {
    bg_color: "#1f1b18", secondary_bg_color: "#141110", text_color: "#f3ede7", hint_color: "#8d837b", link_color: "#f0906f",
    button_color: "#d9603f", button_text_color: "#ffffff", header_bg_color: "#1f1b18", accent_text_color: "#f0906f",
    section_bg_color: "#1f1b18", section_header_text_color: "#f0906f", subtitle_text_color: "#a69b92",
    destructive_text_color: "#ff6b5b", bottom_bar_bg_color: "#1f1b18",
  },
};
export type ThemeName = keyof typeof THEMES;
const BOT = "kruzhevo_board_bot";
const MOD_CHAT = -1001000000001;
const time = (d: number) => new Date(d * 1000).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });

export function Phone({ personas, initial, theme, label }: { personas: Persona[]; initial: number; theme: ThemeName; label: string }) {
  const [uid, setUid] = useState(initial);
  const [st, setSt] = useState<State | null>(null);
  const home = (id: number) => (personas.find((x) => x.id === id)?.role === "moderator" ? MOD_CHAT : id);
  const [chatId, setChatId] = useState<number | null>(() => home(initial));
  const [app, setApp] = useState<{ start: string; path: string; key: number } | null>(null);
  const [toast, setToast] = useState("");
  const lastToast = useRef(Date.now() / 1000);
  const p = personas.find((x) => x.id === uid)!;

  const poll = useCallback(async () => {
    try {
      const r = await fetch(`/twin/tg/_emu/state?user_id=${uid}&since=${lastToast.current}`);
      if (!r.ok) return;
      const d: State = await r.json();
      setSt(d);
      if (d.toasts.length) {
        lastToast.current = Math.max(...d.toasts.map((t) => t.at));
        flash(d.toasts[d.toasts.length - 1].text);
      }
    } catch { /* сервер перезапускается */ }
  }, [uid]);
  useEffect(() => {
    lastToast.current = Date.now() / 1000;
    poll();
    const t = setInterval(poll, 1200);
    return () => clearInterval(t);
  }, [poll]);

  const flash = (t: string) => { setToast(t); setTimeout(() => setToast((c) => (c === t ? "" : c)), 2800); };
  const switchPersona = (id: number) => { setUid(id); setChatId(home(id)); setApp(null); setSt(null); };
  const openApp = (start = "", path = "") => setApp({ start, path, key: Date.now() });

  /** t.me-ссылки, как их обработал бы Telegram */
  const openTg = (url: string) => {
    const u = new URL(url, "https://t.me");
    const path = u.pathname.replace(/^\//, "");
    if (path === BOT || path.startsWith(`${BOT}/`)) {
      const sp = u.searchParams.get("startapp") ?? u.searchParams.get("start") ?? "";
      if (u.searchParams.has("startapp") || sp.startsWith("l_")) { openApp(sp); return; }
      setApp(null); setChatId(uid); return;
    }
    if (path === "share/url") { flash("Telegram откроет выбор чата, чтобы поделиться ссылкой"); return; }
    flash(`В Telegram откроется личный чат с @${path}`);
  };

  const chats = st?.chats ?? [];
  const cur = chats.find((c) => c.chat.id === chatId);

  return (
    <div className="phone-col">
      <div className="phone-top">
        <span className="ph-label">{label}</span>
        <select value={uid} onChange={(e) => switchPersona(Number(e.target.value))} aria-label="Персонаж">
          {personas.map((x) => <option key={x.id} value={x.id}>{x.first_name} — {x.hint}</option>)}
        </select>
      </div>
      <div className={`phone theme-${theme}`}>
        <div className="notch" />
        <div className="status-bar"><span>9:41</span><span>⭐ {st?.stars ?? p.stars}</span></div>
        {!cur ? (
          <ChatList chats={chats} me={p} onOpen={setChatId} />
        ) : (
          <ChatView chat={cur} me={p} onBack={() => setChatId(null)} onOpenApp={openApp} onTgLink={openTg}
                    onSend={async (text) => {
                      await fetch("/twin/tg/_emu/send", { method: "POST", headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ user_id: uid, chat_id: cur.chat.id, text }) });
                      setTimeout(poll, 300);
                    }}
                    onCallback={async (m, data) => {
                      await fetch("/twin/tg/_emu/callback", { method: "POST", headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ user_id: uid, chat_id: cur.chat.id, message_id: m.message_id, data }) });
                      setTimeout(poll, 400);
                    }} />
        )}
        {app && <MiniApp key={`${uid}-${app.key}`} uid={uid} start={app.start} path={app.path} theme={theme} onClose={() => { setApp(null); poll(); }}
                         onTgLink={openTg} onToast={flash} stars={st?.stars ?? 0} afterPay={poll} />}
        {toast && <div className="ph-toast">{toast}</div>}
      </div>
    </div>
  );
}

function ChatList({ chats, me, onOpen }: { chats: Chat[]; me: Persona; onOpen: (id: number) => void }) {
  return (
    <div className="tg-screen">
      <div className="tg-head"><b>Чаты</b></div>
      <div className="tg-list">
        {chats.map((c) => {
          const last = c.messages[c.messages.length - 1];
          const name = c.chat.id === me.id ? "Кружево · доска мастеров" : c.chat.title;
          return (
            <button key={c.chat.id} className="tg-row" onClick={() => onOpen(c.chat.id)}>
              <div className={`tg-ava${c.chat.id === me.id ? " bot" : " group"}`}>{c.chat.id === me.id ? "🧶" : "🛡"}</div>
              <div className="tg-row-main">
                <div className="tg-row-top"><b>{name}</b><span>{last ? time(last.date) : ""}</span></div>
                <div className="tg-row-last">{last ? (last.caption || last.text || (last.successful_payment ? "⭐ Оплата" : "Фото")).replace(/<[^>]+>/g, "").slice(0, 60) : "Нет сообщений"}</div>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function ChatView({ chat, me, onBack, onOpenApp, onTgLink, onSend, onCallback }: {
  chat: Chat; me: Persona; onBack: () => void; onOpenApp: (s?: string, path?: string) => void; onTgLink: (u: string) => void;
  onSend: (t: string) => void; onCallback: (m: Msg, data: string) => void;
}) {
  const [text, setText] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const isBot = chat.chat.id === me.id;
  const n = chat.messages.length;
  const lastId = chat.messages[n - 1]?.message_id;
  useEffect(() => { box.current?.scrollTo({ top: box.current.scrollHeight }); }, [n, lastId]);

  const clickBtn = (m: Msg, b: Btn) => {
    if (b.callback_data) onCallback(m, b.callback_data);
    else if (b.web_app) {
      const u = new URL(b.web_app.url, location.origin);
      onOpenApp("", u.pathname.replace(/^\/app/, "") + u.search);
    } else if (b.url) {
      if (/^https?:\/\/t\.me\//.test(b.url)) { onTgLink(b.url); return; }
      const u = new URL(b.url, location.origin); // ссылки на админку — открываем на этом же стенде
      window.open(/^\/(admin|app)/.test(u.pathname) ? location.origin + u.pathname + u.search + u.hash : b.url, "_blank");
    }
  };

  return (
    <div className="tg-screen chat">
      <div className="tg-head">
        <button className="tg-back" onClick={onBack} aria-label="Назад">‹</button>
        <div className={`tg-ava sm${isBot ? " bot" : " group"}`}>{isBot ? "🧶" : "🛡"}</div>
        <div className="tg-title"><b>{isBot ? "Кружево · доска мастеров" : chat.chat.title}</b><span>{isBot ? "бот" : "группа · бот-модератор"}</span></div>
      </div>
      <div className="tg-msgs" ref={box}>
        {chat.messages.map((m) => {
          const mine = m.from?.id === me.id;
          const photo = m.photo?.[m.photo.length - 1]?.url;
          const kb = m.reply_markup?.inline_keyboard;
          return (
            <div key={m.message_id} className={`tg-msg ${mine ? "out" : "in"}`}>
              {!mine && !isBot && m.from && <div className="tg-from">{m.from.first_name}</div>}
              <div className={`bubble${photo ? " ph" : ""}`}>
                {photo && <img src={photo} alt="" />}
                {m.successful_payment && <div className="pay-msg">⭐ Вы оплатили {m.successful_payment.total_amount} звёзд</div>}
                {(m.text || m.caption) && <div className="tg-text" dangerouslySetInnerHTML={{ __html: safeHtml(m.text || m.caption || "") }} />}
                <span className="tg-time">{m.edited ? "изм. " : ""}{time(m.date)}</span>
              </div>
              {kb && (
                <div className="tg-kb">
                  {kb.map((row, i) => (
                    <div key={i} className="tg-kb-row">
                      {row.map((b, j) => (
                        <button key={j} onClick={() => clickBtn(m, b)}>
                          {b.text}{b.url || b.web_app ? <span className="kb-ic">{b.web_app ? "▣" : "↗"}</span> : null}
                        </button>
                      ))}
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <form className="tg-input" onSubmit={(e) => { e.preventDefault(); if (text.trim()) { onSend(text.trim()); setText(""); } }}>
        {isBot && <button type="button" className="menu-btn" onClick={() => onOpenApp()}>▣ Доска</button>}
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={isBot ? "/start, /my, /subs…" : "Сообщение"} />
        <button type="submit" className="send" aria-label="Отправить">➤</button>
      </form>
    </div>
  );
}

/** Окно Mini App: iframe + «клиент Telegram» по протоколу Telegram Web (postMessage) */
function MiniApp({ uid, start, path, theme, onClose, onTgLink, onToast, stars, afterPay }: {
  uid: number; start: string; path: string; theme: ThemeName; onClose: () => void; onTgLink: (u: string) => void;
  onToast: (t: string) => void; stars: number; afterPay: () => void;
}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [src, setSrc] = useState("");
  const [main, setMain] = useState<MainBtn | null>(null);
  const [back, setBack] = useState(false);
  const [confirmClose, setConfirmClose] = useState(false);
  const [invoice, setInvoice] = useState<Invoice | null>(null);
  const [paying, setPaying] = useState<"" | "wait" | "fail">("");
  const [payErr, setPayErr] = useState("");
  const [popup, setPopup] = useState<Popup | null>(null);
  const [shake, setShake] = useState(false);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    fetch(`/twin/tg/_emu/initdata?user_id=${uid}&start_param=${encodeURIComponent(start)}`).then((r) => r.json()).then((d) => {
      const h = new URLSearchParams({
        tgWebAppData: d.init_data, tgWebAppVersion: "8.0", tgWebAppPlatform: "weba",
        tgWebAppThemeParams: JSON.stringify(THEMES[theme]), ...(start ? { tgWebAppStartParam: start } : {}),
      });
      setSrc(`/app${path.startsWith("/") ? path : "/" + path}#${h.toString()}`);
    });
  }, [uid, start, path]); // eslint-disable-line react-hooks/exhaustive-deps

  const send = useCallback((eventType: string, eventData?: unknown) => {
    frame.current?.contentWindow?.postMessage(JSON.stringify({ eventType, eventData }), location.origin);
  }, []);
  useEffect(() => { send("theme_changed", { theme_params: THEMES[theme] }); }, [theme, send]);

  const close = () => {
    if (confirmClose && !window.confirm("Изменения могут не сохраниться. Закрыть?")) return;
    onClose();
  };

  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      if (e.source !== frame.current?.contentWindow) return;
      let m: { eventType: string; eventData: Record<string, unknown> };
      try { m = JSON.parse(e.data); } catch { return; }
      const d = m.eventData || {};
      switch (m.eventType) {
        case "web_app_ready": setReady(true); break;
        case "web_app_request_theme": send("theme_changed", { theme_params: THEMES[theme] }); break;
        case "web_app_request_viewport": {
          const h = frame.current?.clientHeight ?? 600;
          send("viewport_changed", { height: h, width: frame.current?.clientWidth, is_expanded: true, is_state_stable: true });
          break;
        }
        case "web_app_setup_main_button": setMain(d as unknown as MainBtn); break;
        case "web_app_setup_back_button": setBack(!!d.is_visible); break;
        case "web_app_setup_closing_behavior": setConfirmClose(!!d.need_confirmation); break;
        case "web_app_close": onClose(); break;
        case "web_app_trigger_haptic_feedback": setShake(true); setTimeout(() => setShake(false), 160); break;
        case "web_app_open_tg_link": onTgLink(`https://t.me${d.path_full}`); break;
        case "web_app_open_link": window.open(String(d.url), "_blank"); break;
        case "web_app_open_popup": setPopup(d as unknown as Popup); break;
        case "web_app_open_invoice":
          fetch(`/twin/tg/_emu/invoice/${d.slug}`).then((r) => r.json()).then((inv) => { setPayErr(""); setPaying(""); setInvoice({ ...inv, slug: String(d.slug) }); });
          break;
      }
    };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, [theme, send, onClose, onTgLink]);

  const closeInvoice = (status: string) => {
    if (invoice) send("invoice_closed", { slug: invoice.slug, status });
    setInvoice(null);
  };
  const pay = async () => {
    if (!invoice) return;
    setPaying("wait");
    const r = await fetch("/twin/tg/_emu/pay", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: uid, slug: invoice.slug }) }).then((x) => x.json());
    afterPay();
    if (r.status === "paid") { onToast(`Оплачено ${invoice.total_amount} ⭐`); closeInvoice("paid"); }
    else { setPaying("fail"); setPayErr(r.error || "Платёж не прошёл"); }
  };

  return (
    <div className={`miniapp${shake ? " shake" : ""}`}>
      <div className="ma-head">
        {back ? <button onClick={() => send("back_button_pressed")}>‹ Назад</button> : <button onClick={close}>✕ Закрыть</button>}
        <div className="ma-title"><b>Кружево</b><span>мини-приложение</span></div>
        <button onClick={() => { setReady(false); send("reload_iframe"); frame.current?.contentWindow?.location.reload(); }} title="Перезагрузить">⟳</button>
      </div>
      {!ready && <div className="ma-loading"><div className="spin" /></div>}
      {src && <iframe ref={frame} src={src} title="Mini App" onLoad={() => setTimeout(() => setReady(true), 1500)} />}
      {main?.is_visible && (
        <button className="ma-main" disabled={!main.is_active || main.is_progress_visible}
                style={{ background: main.color, color: main.text_color }} onClick={() => send("main_button_pressed")}>
          {main.is_progress_visible ? <span className="spin light" /> : main.text}
        </button>
      )}
      {popup && (
        <div className="ma-modal" onClick={() => { send("popup_closed", {}); setPopup(null); }}>
          <div className="popup" onClick={(e) => e.stopPropagation()}>
            {popup.title && <b>{popup.title}</b>}
            <p>{popup.message}</p>
            <div className="popup-btns">
              {popup.buttons.map((b) => (
                <button key={b.id} className={b.type === "destructive" ? "danger" : ""}
                        onClick={() => { send("popup_closed", { button_id: b.id }); setPopup(null); }}>
                  {b.text || ({ ok: "OK", close: "Закрыть", cancel: "Отмена" } as Record<string, string>)[b.type] || b.type}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
      {invoice && (
        <div className="ma-modal bottom" onClick={() => paying !== "wait" && closeInvoice("cancelled")}>
          <div className="stars-sheet" onClick={(e) => e.stopPropagation()}>
            <div className="ss-head"><span>Подтвердите покупку</span><button onClick={() => closeInvoice("cancelled")} disabled={paying === "wait"}>✕</button></div>
            <div className="ss-star">⭐</div>
            <b className="ss-title">{invoice.title}</b>
            <p className="ss-desc">{invoice.description}</p>
            <div className="ss-bal">Баланс: <b>{stars} ⭐</b></div>
            {paying === "fail" && <div className="ss-err">{payErr}</div>}
            <button className="ss-pay" onClick={pay} disabled={paying === "wait" || invoice.status === "paid"}>
              {paying === "wait" ? "Бот подтверждает заказ…" : `Подтвердить и оплатить ⭐ ${invoice.total_amount}`}
            </button>
            <p className="ss-note">Демо: звёзды списываются с баланса персонажа в двойнике Telegram. Бот получает pre_checkout_query и successful_payment — как в настоящем Telegram.</p>
          </div>
        </div>
      )}
    </div>
  );
}

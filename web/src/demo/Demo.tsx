import { useEffect, useState } from "react";
import { Phone, type Persona, type ThemeName } from "./Phone";

type Health = { seed: string; twins: Record<string, boolean> };

export function Demo() {
  const [personas, setPersonas] = useState<Persona[] | null>(null);
  const [theme, setTheme] = useState<ThemeName>(() => (localStorage.getItem("emu-theme") as ThemeName) || "light");
  const [health, setHealth] = useState<Health | null>(null);
  const [gen, setGen] = useState(0);
  const [resetting, setResetting] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    let stop = false;
    const tick = async () => {
      try {
        const h: Health = await fetch("/api/health").then((r) => r.json());
        if (stop) return;
        setHealth(h);
        if (h.seed === "done") {
          const d = await fetch("/twin/tg/_emu/personas").then((r) => {
            if (!r.ok) throw new Error("Эмулятор доступен только в демо-режиме (без BOT_TOKEN)");
            return r.json();
          });
          setPersonas(d.personas);
          return;
        }
      } catch (e) { setErr((e as Error).message); return; }
      setTimeout(tick, 1000);
    };
    tick();
    return () => { stop = true; };
  }, [gen]);
  useEffect(() => { localStorage.setItem("emu-theme", theme); }, [theme]);

  const reset = async () => {
    if (!confirm("Сбросить демо: объявления, чаты, звёзды и оплаты вернутся к исходным?")) return;
    setResetting(true);
    await fetch("/api/demo/reset", { method: "POST" });
    setPersonas(null);
    setTimeout(() => { setGen((g) => g + 1); setResetting(false); }, 800);
  };

  return (
    <div className={`demo theme-page-${theme}`}>
      <header className="demo-head">
        <div className="demo-brand">
          <span className="demo-logo">🧶</span>
          <div><b>Кружево</b> — доска мастеров в Telegram Mini App<small>демо-стенд: Telegram, хранилище S3 и ИИ-модератор работают как двойники</small></div>
        </div>
        <div className="demo-actions">
          <button onClick={() => setTheme(theme === "light" ? "dark" : "light")}>{theme === "light" ? "🌙 Тёмная тема" : "☀️ Светлая тема"}</button>
          <a href="/admin/" target="_blank" rel="noopener">🛡 Админка модератора ↗</a>
          <a href="/docs" target="_blank" rel="noopener">API ↗</a>
          <button onClick={reset} disabled={resetting}>{resetting ? "Сбрасываем…" : "↺ Сбросить демо"}</button>
        </div>
      </header>

      {err ? <div className="demo-wait">{err}</div> : !personas ? (
        <div className="demo-wait"><div className="spin" />{health?.seed === "running" ? "Загружаем демо-данные: мастера, объявления, очередь модерации…" : "Подключаемся…"}</div>
      ) : (
        <main className="demo-main">
          <aside className="scenario">
            <h3>Сценарий на 3 минуты</h3>
            <ol>
              <li><b>Слева — Илья, новый мастер.</b> Нажмите «▣ Доска» → «＋ Подать»: категория, фото с телефона или компьютера, описание, предпросмотр.</li>
              <li><b>Справа — Ольга, модератор.</b> В группе «Модераторы» придёт карточка: фото, флаги проверки, вердикт ИИ. Одобрите или отклоните с причиной — прямо кнопками.</li>
              <li>Илье придёт ответ бота. Откройте объявление → «🚀 Продвинуть»: оплата звёздами в окне Telegram, услуга включается сразу.</li>
              <li>Переключите левый телефон на <b>Марию</b>: лента, поиск, фильтры, избранное, «Написать мастеру», жалоба, подписка на поиск.</li>
              <li>В <a href="/admin/" target="_blank" rel="noopener">админке</a> — очередь с рисками, похожие фото, жалобы, возвраты звёзд, правила и статистика.</li>
            </ol>
            <div className="twins">
              <b>Подключение настоящих сервисов</b>
              <span>Ключи в <code>.env</code>: <code>BOT_TOKEN</code> — Telegram и Stars, <code>S3_*</code> — Selectel / Yandex / MinIO, <code>LLM_API_KEY</code> — ИИ-проверка. Код приложения не меняется.</span>
            </div>
          </aside>
          <Phone key={`a${gen}`} personas={personas} initial={5000003} theme={theme} label="Телефон 1" />
          <Phone key={`b${gen}`} personas={personas} initial={5000009} theme={theme} label="Телефон 2" />
        </main>
      )}
    </div>
  );
}

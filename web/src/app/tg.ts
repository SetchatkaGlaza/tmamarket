// Тонкая обёртка над официальным telegram-web-app.js (подключён в app/index.html).
// В Telegram методы уходят в клиент; в браузере-эмуляторе — в родительское окно по протоколу Telegram Web (postMessage).

type BtnParams = { text?: string; color?: string; text_color?: string; is_active?: boolean; is_visible?: boolean };
type Popup = { title?: string; message: string; buttons?: { id?: string; type?: string; text?: string }[] };

export interface WebApp {
  initData: string;
  initDataUnsafe: { user?: { id: number; first_name: string; username?: string }; start_param?: string };
  version: string;
  platform: string;
  colorScheme: "light" | "dark";
  themeParams: Record<string, string>;
  isVersionAtLeast(v: string): boolean;
  ready(): void;
  expand(): void;
  close(): void;
  setHeaderColor(c: string): void;
  setBackgroundColor(c: string): void;
  enableClosingConfirmation(): void;
  disableClosingConfirmation(): void;
  openTelegramLink(url: string): void;
  openLink(url: string): void;
  openInvoice(url: string, cb?: (status: "paid" | "cancelled" | "failed" | "pending") => void): void;
  showPopup(p: Popup, cb?: (id: string) => void): void;
  showAlert(msg: string, cb?: () => void): void;
  showConfirm(msg: string, cb?: (ok: boolean) => void): void;
  onEvent(e: string, cb: (...a: unknown[]) => void): void;
  offEvent(e: string, cb: (...a: unknown[]) => void): void;
  MainButton: {
    setParams(p: BtnParams): void; show(): void; hide(): void; enable(): void; disable(): void;
    showProgress(leave?: boolean): void; hideProgress(): void;
    onClick(cb: () => void): void; offClick(cb: () => void): void;
  };
  BackButton: { show(): void; hide(): void; onClick(cb: () => void): void; offClick(cb: () => void): void };
  HapticFeedback: {
    impactOccurred(s: "light" | "medium" | "heavy" | "rigid" | "soft"): void;
    notificationOccurred(t: "error" | "success" | "warning"): void;
    selectionChanged(): void;
  };
}

declare global {
  interface Window { Telegram?: { WebApp: WebApp } }
}

export const tg: WebApp | undefined = window.Telegram?.WebApp;
export const inTelegram = !!tg?.initData;

export function haptic(kind: "light" | "success" | "error" | "select" = "light") {
  try {
    if (!tg?.isVersionAtLeast("6.1")) return;
    if (kind === "success" || kind === "error") tg.HapticFeedback.notificationOccurred(kind);
    else if (kind === "select") tg.HapticFeedback.selectionChanged();
    else tg.HapticFeedback.impactOccurred("light");
  } catch { /* старый клиент */ }
}

/** Диалог подтверждения: в Telegram — нативный, вне его — confirm(). */
export function confirmAsk(message: string): Promise<boolean> {
  return new Promise((res) => {
    if (tg?.isVersionAtLeast("6.2")) tg.showConfirm(message, (ok) => res(!!ok));
    else res(window.confirm(message));
  });
}

export function openChat(username: string) {
  const url = `https://t.me/${username}`;
  if (tg) tg.openTelegramLink(url);
  else window.open(url, "_blank");
}

export function payInvoice(link: string): Promise<string> {
  return new Promise((res) => {
    if (!tg?.isVersionAtLeast("6.1")) {
      window.open(link, "_blank");
      res("pending");
      return;
    }
    tg.openInvoice(link, (status) => res(status));
  });
}

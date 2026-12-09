import type { Card } from "./api";

const nf = new Intl.NumberFormat("ru-RU");

export function price(c: Pick<Card, "price" | "price_kind">): string {
  if (c.price_kind === "free") return "Даром";
  return (c.price_kind === "from" ? "от " : "") + nf.format(c.price) + " ₽";
}

export function ago(iso: string | null): string {
  if (!iso) return "";
  const d = (Date.now() - new Date(iso).getTime()) / 1000;
  if (d < 90) return "только что";
  if (d < 3600) return `${Math.round(d / 60)} мин назад`;
  if (d < 86400) return `${Math.round(d / 3600)} ч назад`;
  const days = Math.round(d / 86400);
  if (days === 1) return "вчера";
  if (days < 7) return `${days} ${plural(days, "день", "дня", "дней")} назад`;
  return new Date(iso).toLocaleDateString("ru-RU", { day: "numeric", month: "long" });
}

export function until(iso: string | null): string {
  if (!iso) return "";
  return new Date(iso).toLocaleString("ru-RU", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
}

export function plural(n: number, one: string, few: string, many: string): string {
  const m10 = n % 10, m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return one;
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
  return many;
}

export const STAR_RUB = 1.7; // ориентир для покупателя: ~1,6–1,8 ₽ за звезду при покупке в Telegram

/** Сжатие фото в браузере: длинная сторона до 1600 px, JPEG 0.85. HEIC и прочее, что браузер не читает, — как есть. */
export async function compress(file: File, max = 1600): Promise<{ blob: Blob; type: string }> {
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: "from-image" } as ImageBitmapOptions);
    const k = Math.min(1, max / Math.max(bmp.width, bmp.height));
    const w = Math.round(bmp.width * k), h = Math.round(bmp.height * k);
    const cv = document.createElement("canvas");
    cv.width = w; cv.height = h;
    cv.getContext("2d")!.drawImage(bmp, 0, 0, w, h);
    bmp.close();
    const blob = await new Promise<Blob | null>((r) => cv.toBlob(r, "image/jpeg", 0.85));
    if (blob && (blob.size < file.size || file.type !== "image/jpeg")) return { blob, type: "image/jpeg" };
  } catch { /* не удалось декодировать в браузере */ }
  const type = file.type || (file.name.toLowerCase().endsWith(".heic") ? "image/heic" : "image/jpeg");
  return { blob: file, type };
}

/** PUT в S3 по presigned-ссылке с прогрессом. */
export function putWithProgress(url: string, blob: Blob, type: string, onProgress: (p: number) => void): Promise<void> {
  return new Promise((res, rej) => {
    const x = new XMLHttpRequest();
    x.open("PUT", url);
    x.setRequestHeader("Content-Type", type);
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    x.onload = () => (x.status < 300 ? res() : rej(new Error(`S3 ответил ${x.status}`)));
    x.onerror = () => rej(new Error("Сеть недоступна"));
    x.send(blob);
  });
}

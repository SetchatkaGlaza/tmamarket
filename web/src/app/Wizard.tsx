import { useEffect, useRef, useState } from "react";
import type { Nav } from "./App";
import { api, type Flag, type Full } from "./api";
import { haptic, tg } from "./tg";
import { BackButton, MainButton, useToast } from "./ui";
import { compress, price, putWithProgress } from "./util";

type Ph = { lid: string; preview: string; id?: number; url?: string; progress: number; error?: string };
type Form = {
  category: string; title: string; description: string; price: number; price_kind: "fixed" | "from" | "free";
  availability: "ready" | "order"; city: string; delivery: string[];
};
const STEPS = ["Категория", "Фото", "Описание", "Проверка"];
const DRAFT = "draft-v1";

export function Wizard({ nav, editId, onDone }: { nav: Nav; editId?: number; onDone: () => void }) {
  const [step, setStep] = useState(0);
  const [f, setF] = useState<Form>({
    category: "", title: "", description: "", price: 0, price_kind: "fixed", availability: "ready",
    city: nav.me.city || nav.meta.cities[0], delivery: ["pickup"],
  });
  const [photos, setPhotos] = useState<Ph[]>([]);
  const [flags, setFlags] = useState<Flag[]>([]);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Full | null>(null);
  const [loaded, setLoaded] = useState(!editId);
  const file = useRef<HTMLInputElement>(null);
  const toast = useToast();

  // черновик: новое объявление переживает закрытие Mini App
  useEffect(() => {
    if (editId) {
      api<Full>(`/listings/${editId}`).then((l) => {
        setF({ category: l.category, title: l.title, description: l.description, price: l.price, price_kind: l.price_kind,
               availability: l.availability, city: l.city, delivery: l.delivery });
        setPhotos(l.photos.map((p) => ({ lid: `s${p.id}`, preview: p.thumb, id: p.id, url: p.url, progress: 1 })));
        setStep(2);
        setLoaded(true);
      }).catch((e) => toast(e.message, "err"));
      return;
    }
    try {
      const d = JSON.parse(localStorage.getItem(`${DRAFT}-${nav.me.id}`) || "null");
      if (d?.f) { setF(d.f); setPhotos(d.photos || []); setStep(d.step || 0); }
    } catch { /* битый черновик */ }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (editId || result) return;
    const done = photos.filter((p) => p.id);
    localStorage.setItem(`${DRAFT}-${nav.me.id}`, JSON.stringify({ f, photos: done, step }));
  }, [f, photos, step, editId, result, nav.me.id]);
  useEffect(() => {
    const dirty = !!(f.title || photos.length);
    if (dirty && !result) tg?.enableClosingConfirmation?.(); else tg?.disableClosingConfirmation?.();
    return () => tg?.disableClosingConfirmation?.();
  }, [f.title, photos.length, result]);

  // проверка текста «на лету»: телефон, ссылки, стоп-слова
  useEffect(() => {
    if (step < 2) return;
    const t = setTimeout(() => {
      api<{ flags: Flag[] }>("/precheck", { method: "POST", json: { title: f.title, description: f.description } })
        .then((d) => setFlags(d.flags)).catch(() => {});
    }, 500);
    return () => clearTimeout(t);
  }, [f.title, f.description, step]);

  const addFiles = async (list: FileList | null) => {
    if (!list?.length) return;
    const room = nav.meta.max_photos - photos.length;
    const files = Array.from(list).slice(0, room);
    if (list.length > room) toast(`Не больше ${nav.meta.max_photos} фото`, "err");
    const items: Ph[] = files.map((fl) => ({ lid: Math.random().toString(36).slice(2), preview: URL.createObjectURL(fl), progress: 0 }));
    setPhotos((xs) => [...xs, ...items]);
    const upd = (lid: string, p: Partial<Ph>) => setPhotos((xs) => xs.map((x) => (x.lid === lid ? { ...x, ...p } : x)));
    await Promise.all(files.map(async (fl, i) => {
      const it = items[i];
      try {
        const { blob, type } = await compress(fl);
        if (blob.size > nav.meta.max_upload_mb * 1024 * 1024) throw new Error(`больше ${nav.meta.max_upload_mb} МБ`);
        const { uploads } = await api<{ uploads: { key: string; url: string }[] }>("/uploads", { method: "POST", json: { count: 1, content_type: type } });
        await putWithProgress(uploads[0].url, blob, type, (p) => upd(it.lid, { progress: p * 0.9 }));
        const ph = await api<{ id: number; url: string; thumb: string }>("/photos", { method: "POST", json: { key: uploads[0].key } });
        upd(it.lid, { id: ph.id, url: ph.url, preview: ph.thumb, progress: 1 });
        URL.revokeObjectURL(it.preview);
      } catch (e) {
        upd(it.lid, { error: (e as Error).message, progress: 0 });
      }
    }));
  };

  const go = (n: number) => { haptic("select"); setStep(n); window.scrollTo(0, 0); };
  const ready = photos.filter((p) => p.id);
  const uploading = photos.some((p) => !p.id && !p.error);
  const blockers = flags.filter((x) => x.level === "block");
  const okText = f.title.trim().length >= 5 && f.description.trim().length >= 20 && (f.price_kind === "free" || f.price > 0) && f.delivery.length > 0;
  const can = [!!f.category, ready.length > 0 && !uploading, okText, okText && ready.length > 0][step];
  const cat = nav.meta.categories.find((c) => c.slug === f.category);

  const submit = async () => {
    setBusy(true);
    try {
      const body = { ...f, price: f.price_kind === "free" ? 0 : f.price, photo_ids: ready.map((p) => p.id) };
      const l = await api<Full>(editId ? `/listings/${editId}` : "/listings", { method: editId ? "PUT" : "POST", json: body });
      localStorage.removeItem(`${DRAFT}-${nav.me.id}`);
      haptic("success");
      setResult(l);
      nav.refreshMe();
    } catch (e) {
      toast((e as Error).message, "err");
    } finally {
      setBusy(false);
    }
  };

  const back = () => (step > 0 && !(editId && step === 2) ? go(step - 1) : editId ? nav.back() : nav.tab("feed"));

  if (!loaded) return <div className="overlay"><div className="fatal"><div className="spinner" /></div></div>;

  if (result) {
    const live = result.status === "active";
    return (
      <div className="overlay wizard">
        <div className="sent-screen">
          <div className="sent-ic">{live ? "🎉" : "⏳"}</div>
          <h2>{live ? "Опубликовано!" : "Отправлено на модерацию"}</h2>
          <p>{live ? "Вы проверенный мастер, а в объявлении не нашлось нарушений — оно сразу появилось в ленте."
                   : "Модератор посмотрит объявление — обычно это занимает до часа. Ответ придёт в чат с ботом."}</p>
          {result.status === "pending" && flags.some((x) => x.level !== "info") && (
            <p className="hint">Модератор обратит внимание на замечания проверки — если что-то не так, вернём с причиной.</p>
          )}
          <button className="btn primary" onClick={onDone}>К моим объявлениям</button>
          {live && <button className="btn ghost" onClick={() => nav.open(result.id)}>Открыть объявление</button>}
        </div>
      </div>
    );
  }

  return (
    <div className="overlay wizard">
      <BackButton onClick={back} />
      <div className="steps">
        {STEPS.map((s, i) => <div key={s} className={i < step ? "done" : i === step ? "on" : ""}><i />{s}</div>)}
      </div>

      {step === 0 && (
        <section>
          <h2>{editId ? "Категория" : "Что вы продаёте?"}</h2>
          <div className="cat-grid">
            {nav.meta.categories.map((c) => (
              <button key={c.slug} className={f.category === c.slug ? "on" : ""}
                      onClick={() => { setF({ ...f, category: c.slug }); setTimeout(() => go(1), 150); }}>
                <span className="ce">{c.emoji}</span>{c.name}
              </button>
            ))}
          </div>
        </section>
      )}

      {step === 1 && (
        <section>
          <h2>Фото работы</h2>
          <p className="hint">До {nav.meta.max_photos} фото. Первое — обложка в ленте. Снимайте при дневном свете, на однотонном фоне. Фото сжимаются прямо в телефоне.</p>
          <div className="ph-grid">
            {photos.map((p, i) => (
              <div key={p.lid} className={`ph-item${p.error ? " err" : ""}`}>
                <img src={p.preview} alt="" />
                {i === 0 && p.id && <span className="cover">обложка</span>}
                {!p.id && !p.error && <div className="prog"><i style={{ width: `${Math.round(p.progress * 100)}%` }} /></div>}
                {p.error && <div className="ph-err">Ошибка: {p.error}</div>}
                <button className="ph-del" onClick={() => setPhotos((xs) => xs.filter((x) => x.lid !== p.lid))} aria-label="Удалить">✕</button>
                {i > 0 && p.id && (
                  <button className="ph-first" onClick={() => setPhotos((xs) => [p, ...xs.filter((x) => x.lid !== p.lid)])}>сделать обложкой</button>
                )}
              </div>
            ))}
            {photos.length < nav.meta.max_photos && (
              <button className="ph-add" onClick={() => file.current?.click()}>
                <span>＋</span>{photos.length ? "Ещё фото" : "Добавить фото"}
              </button>
            )}
          </div>
          <input ref={file} type="file" accept="image/*" multiple hidden onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} />
        </section>
      )}

      {step === 2 && (
        <section className="form">
          <h2>Расскажите о работе</h2>
          <label className="fl">Название <span className="cnt">{f.title.length}/80</span></label>
          <input value={f.title} maxLength={80} placeholder="Например: Плед из мериноса, 130×170"
                 onChange={(e) => setF({ ...f, title: e.target.value })} />
          <label className="fl">Описание <span className="cnt">{f.description.length}/3000</span></label>
          <textarea rows={6} value={f.description} maxLength={3000}
                    placeholder="Материалы, размеры, уход, сроки изготовления. Контакты не указывайте — покупатель напишет вам кнопкой."
                    onChange={(e) => setF({ ...f, description: e.target.value })} />
          {flags.filter((x) => x.level !== "info" || x.code === "short").map((x, i) => (
            <div key={i} className={`flag ${x.level}`}>{x.level === "block" ? "⛔" : "⚠️"} {x.text}</div>
          ))}
          <label className="fl">Цена</label>
          <div className="seg">
            {([["fixed", "Цена"], ["from", "От"], ["free", "Даром"]] as const).map(([v, l]) => (
              <button key={v} className={f.price_kind === v ? "on" : ""} onClick={() => setF({ ...f, price_kind: v })}>{l}</button>
            ))}
          </div>
          {f.price_kind !== "free" && (
            <div className="price-in">
              <input inputMode="numeric" value={f.price || ""} placeholder="0"
                     onChange={(e) => setF({ ...f, price: Math.min(10_000_000, Number(e.target.value.replace(/\D/g, "")) || 0) })} />
              <span>₽</span>
            </div>
          )}
          <label className="fl">Наличие</label>
          <div className="seg">
            {([["ready", "Готовое"], ["order", "На заказ"]] as const).map(([v, l]) => (
              <button key={v} className={f.availability === v ? "on" : ""} onClick={() => setF({ ...f, availability: v })}>{l}</button>
            ))}
          </div>
          <label className="fl">Город</label>
          <select value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })}>
            {nav.meta.cities.map((c) => <option key={c}>{c}</option>)}
          </select>
          <label className="fl">Как передать</label>
          <div className="checks">
            {Object.entries(nav.meta.delivery).map(([k, v]) => (
              <label key={k} className={f.delivery.includes(k) ? "on" : ""}>
                <input type="checkbox" checked={f.delivery.includes(k)}
                       onChange={() => setF({ ...f, delivery: f.delivery.includes(k) ? f.delivery.filter((x) => x !== k) : [...f.delivery, k] })} />
                {v}
              </label>
            ))}
          </div>
          {editId && <button className="link" onClick={() => go(1)}>Изменить фото ({ready.length}) · категорию: {cat?.name}</button>}
        </section>
      )}

      {step === 3 && (
        <section>
          <h2>Так увидят покупатели</h2>
          <div className="preview">
            <div className="pv-gal">{ready.map((p) => <img key={p.lid} src={p.url || p.preview} alt="" />)}</div>
            <div className="pv-body">
              <div className="l-price">{price(f)}</div>
              <div className="l-title">{f.title}</div>
              <div className="l-tags"><span>{cat?.emoji} {cat?.name}</span><span>{f.availability === "order" ? "На заказ" : "Готовое изделие"}</span><span>📍 {f.city}</span></div>
              <p className="l-desc">{f.description}</p>
              <div className="l-deliv"><b>Получение:</b> {f.delivery.map((d) => nav.meta.delivery[d]).join(" · ")}</div>
            </div>
          </div>
          {blockers.length > 0 && (
            <div className="flag block">⛔ Объявление, скорее всего, отклонят: {blockers.map((x) => x.text).join("; ")}. <button className="link" onClick={() => go(2)}>Исправить</button></div>
          )}
          <p className="hint">{nav.me.trusted
            ? "Вы проверенный мастер: если проверка не найдёт нарушений, объявление появится сразу."
            : "После отправки объявление проверит модератор. Обычно — в течение часа."}</p>
        </section>
      )}

      <MainButton
        text={step < 3 ? (step === 1 && uploading ? "Загружаем фото…" : "Далее") : editId ? "Сохранить и отправить" : nav.me.trusted ? "Опубликовать" : "Отправить на модерацию"}
        disabled={!can} progress={busy}
        onClick={() => (step < 3 ? go(step + 1) : submit())} />
    </div>
  );
}

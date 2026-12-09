# Публикация на GitHub

Репозиторий: **github.com/SetchatkaGlaza/tmamarket**.

Если его ещё нет, создайте пустой:
1. github.com → **New repository**.
2. Имя `tmamarket`, **Public**.
3. Без README, .gitignore и лицензии: они уже есть в архиве.
4. **Create repository**.

## 1. Залить код (Git Bash)

1. Распакуйте `A3_tmamarket.zip`, например в `C:\Projects`. Получится папка `C:\Projects\tmamarket`.
2. В папке `tmamarket` кликните правой кнопкой → **Open Git Bash here**.
3. Вставьте команды по одной (`Shift + Insert`):

```bash
git init
git add .
git commit -m "Кружево: доска объявлений в Telegram Mini App с модерацией и оплатой Stars"
git branch -M main
git remote add origin https://github.com/SetchatkaGlaza/tmamarket.git
git push -u origin main
```

**Проверка:**
- На странице репозитория появится README со скриншотами.
- Через 5–8 минут во вкладке **Actions** CI покажет зелёную галочку по трём задачам: backend, web, docker.

## 2. Оформить страницу

**About → шестерёнка:**

- **Description:**
  ```text
  Доска объявлений в Telegram Mini App: лента, поиск, подача с фото в S3, модерация (автофлаги, pHash-дубли, ИИ) в веб-админке и кнопками в боте, продвижение за Telegram Stars. React + FastAPI + aiogram, эмулятор Telegram для демо.
  ```
- **Website:** `https://setchatkaglaza.github.io/tmamarket/` (после пункта 3).
- **Topics:**
  ```text
  telegram-mini-app telegram-web-app telegram-bot telegram-stars aiogram fastapi react typescript vite marketplace classifieds moderation phash s3 postgresql full-text-search python docker
  ```
- **Save changes**.

**Картинка для ссылок:** **Settings** → **Social preview** → **Edit** → `docs/github/social-preview.jpg`.

**Закрепить в профиле:** **Customize your pins** → `tmamarket` → **Save pins**.

## 3. Страница кейса (GitHub Pages)

**Settings** → **Pages** → **Deploy from a branch** → `main`, папка `/docs` → **Save**.
Через минуту страница откроется по адресу `https://setchatkaglaza.github.io/tmamarket/`.

Это статическая витрина. Само приложение на GitHub Pages не работает, ему нужен сервер (см. пункт 6).

## 4. Что не попадёт в репозиторий

`.gitignore` уже настроен. Не попадут:
- `.env`;
- `backend/data/` (база, фото, чаты двойника);
- `backend/static/` (собранный фронтенд);
- `web/node_modules`, `web/dist`;
- `__pycache__`;
- `_gen/`.

Перед `git push` проверьте командой `git status`, что `.env` нет в списке.

**Попадают специально:**
- `backend/app/demo/photos`: 28 демо-фото, на них загружается демо;
- `web/public/telegram-web-app.js`: официальный SDK Telegram, чтобы эмулятор работал без интернета;
- `docs/screenshots`, `docs/kwork`, `docs/github`: картинки для README, лендинга и портфолио.

## 5. CI

`.github/workflows/ci.yml` запускается при каждом `git push`:

- **backend:** 38 тестов на Python 3.13. Среди них живые: приложение поднимается целиком и проходит сценарий
  «подача → модерация кнопкой в боте → оплата звёздами → возврат».
- **web:** проверка типов TypeScript, vitest, сборка Vite.
- **docker:** сборка образа.

Ключи не нужны: Telegram, S3 и ИИ работают на двойниках.

## 6. Живое демо

Нужен VPS с Docker и поддомен с HTTPS, например `board.ваш-домен.ru`. Порядок описан в [DEPLOY.md](DEPLOY.md).

Для публичного демо:
- оставьте `DEMO_MODE=true`: на главной будет эмулятор Telegram;
- не задавайте `BOT_TOKEN`, `S3_*` и `LLM_API_KEY`, тогда посетители работают с двойниками и ничего не тратят;
- демо сбрасывается кнопкой «Сбросить демо» или по cron: `docker compose down -v && docker compose up -d`.

**Демо в настоящем Telegram:** создайте отдельного тестового бота, задайте `BOT_TOKEN` и `PUBLIC_URL` с HTTPS.
Mini App откроется прямо в Telegram. Оплата Stars будет настоящей, поэтому проверяйте её на минимальных суммах и
возвращайте звёзды из админки.

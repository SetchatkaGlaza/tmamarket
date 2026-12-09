# Запуск в продакшене

## 1. Бот

1. Создайте бота в @BotFather командой `/newbot` и возьмите токен.
2. Для Stars отдельный платёжный провайдер не нужен: оплата в валюте `XTR` работает по токену бота.
3. Если нужен прямой адрес вида `t.me/<бот>/<app>`, создайте Mini App командой `/newapp` и укажите URL `https://ваш-домен/app/`.
   Это необязательно: кнопку меню «Доска» и кнопки в сообщениях бот выставляет сам при старте.
4. Создайте группу модераторов, добавьте туда бота и узнайте id группы (вида `-100…`).

## 2. `.env`

```env
APP_ENV=prod
DEMO_MODE=false
PUBLIC_URL=https://board.example.ru        # обязательно HTTPS: Telegram открывает Mini App только по https
ADMIN_TOKEN=длинный-случайный-пароль
DATABASE_URL=postgresql+asyncpg://kruzhevo:пароль@db:5432/kruzhevo

BOT_TOKEN=123456:ABC…
MODERATOR_IDS=111111111,222222222
MODERATION_CHAT_ID=-1001234567890

S3_ENDPOINT=https://s3.ru-1.storage.selcloud.ru   # или http://minio:9000
S3_BUCKET=kruzhevo
S3_ACCESS_KEY=…
S3_SECRET_KEY=…
S3_PUBLIC_URL=https://cdn.example.ru               # публичный домен бакета или CDN

LLM_API_KEY=…            # Polza AI / OpenAI / любой OpenAI-совместимый; пусто — работает двойник-эвристика
```

## 3. Запуск

```bash
docker compose --profile prod up -d --build    # app + PostgreSQL 17 + MinIO
```

- **Без своего S3:** уберите `minio` и укажите облачный бакет.
- **Бакет:** чтение публичное (`GET` на `p/*`), запись только по presigned-ссылкам.
- **CORS бакета:** разрешите `PUT` с вашего домена, иначе браузер не загрузит фото.

## 4. HTTPS

Поставьте перед приложением nginx или Caddy с сертификатом. Пример для Caddy:

```
board.example.ru {
    reverse_proxy app:8000
}
```

Приложение запускается с `--proxy-headers`, поэтому адреса строятся правильно за прокси.

## 5. Проверка

- `https://board.example.ru/api/health` должен ответить так: `twins` все `false`, а `db` = `postgresql`.
- Напишите боту `/start`. Должна появиться кнопка «Доска», а Mini App — открыться с вашими данными Telegram.
- Подайте тестовое объявление. В группу модераторов придёт карточка: одобрите её кнопкой.
- В `/admin` войдите по `ADMIN_TOKEN`.

## Резервные копии

- **PostgreSQL:** `pg_dump` по расписанию.
- **Фото:** лежат в S3, версионирование бакета включается в панели облака.

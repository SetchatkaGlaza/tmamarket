# Двойники и боевые сервисы

Каждый внешний сервис включается ключом в `.env`. Пока ключа нет, работает двойник внутри приложения.
Двойник говорит по тому же HTTP-протоколу, поэтому код приложения в обоих случаях одинаковый:
он просто ходит на другой адрес.

## Telegram Bot API — `twins/telegram.py`

- **Адрес:** `/twin/tg/bot<token>/<method>`. aiogram настраивается на него через `TelegramAPIServer`, как на собственный Bot API сервер.
- **Методы:** `getMe`, `getUpdates` (long polling), `sendMessage`, `sendPhoto`, `editMessageText`, `editMessageReplyMarkup`,
  `editMessageCaption`, `answerCallbackQuery`, `setMyCommands`, `setMyDescription`, `setChatMenuButton`,
  `createInvoiceLink`, `answerPreCheckoutQuery`, `refundStarPayment`, `deleteWebhook`.
- **Эмулятор** (`/twin/tg/_emu/*`) нужен для демо-страницы:
  - персонажи и их initData, подписанная тем же токеном;
  - чаты;
  - нажатия кнопок;
  - окно оплаты звёздами с балансом.
  Оплата проходит настоящую цепочку `pre_checkout_query` → `successful_payment`.
- **Включение настоящего Telegram:** `BOT_TOKEN`. Эмулятор при этом остаётся только для демо.

## S3 — `twins/s3.py`

- **Адрес:** `/twin/s3/<bucket>/<key>`. Поддерживаются `PUT`, `GET` и `DELETE` с presigned-подписью **AWS SigV4**.
  Неверная подпись или истёкшая ссылка дают 403, как у настоящего S3.
- **Файлы** лежат в `data/s3/`.
- **Включение настоящего S3:** `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`. Подходят Selectel, Yandex Object Storage, MinIO, AWS.

## ИИ-модерация — `twins/llm.py`

- **Адрес:** `/twin/llm/v1/chat/completions`, формат OpenAI.
  Ответ — JSON с полями `verdict` (approve / review / reject), `reason`, `summary`, `handmade`, `category_ok`,
  `suggested_category`, `fixes`.
- **Двойник — детерминированная эвристика:** контакты, бренды, слова «оптом / фабричный», категория по словарю.
  Это не нейросеть, она нужна, чтобы демо и тесты вели себя предсказуемо.
- **Включение настоящей модели:** `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`. Модель получает текст, флаги и до 3 фото.
  Расход токенов виден в «Статистике».
- **Если модель недоступна или ответила не JSON**, объявление всё равно попадает в очередь, просто без вердикта ИИ.
  Модерация не блокируется.

## Что можно подключить дополнительно

- **ЮKassa / CloudPayments** — оплата продвижения картой, если аудитория не может купить Stars.
- **Вебхук вместо long polling** для высокой нагрузки.
- **Автопостинг одобренных объявлений в канал сообщества.**

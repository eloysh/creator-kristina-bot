# Creator Kristina — Telegram Bot + Mini App (Hugging Face Inference Providers)

MVP-проект: Telegram-бот + Mini App (WebApp) с генерацией **чат / картинка / видео** через **Hugging Face Inference Providers**.

Функции:
- 2 бесплатные генерации каждому
- Далее: PRO подписка на 30 дней за Telegram Stars
- Реферальная ссылка: новый пользователь по ссылке = +1 генерация рефералу

## Быстрый запуск локально
1) Создай `.env` (см. `.env.example`)
2) Установи зависимости и запусти:

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Деплой на Render
Подключи репозиторий и используй `render.yaml`.

После первого деплоя возьми публичный URL и задай:
- `PUBLIC_BASE_URL=https://...onrender.com`
- `BOT_USERNAME=...` (без @)

## BotFather
- /newbot
- /setdomain -> домен твоего backend (Render)
- /setcommands -> /start /status /buy


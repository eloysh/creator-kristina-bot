from __future__ import annotations

import os
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .config import settings
from .db import (
    add_credits,
    consume_generation,
    get_user,
    init_db,
    log_generation,
    log_payment,
    set_referrer,
    set_subscription,
    upsert_user,
)
from .hf_client import generate_chat, generate_image, generate_video
from .telegram_api import tg_api
from .tg_webapp_auth import InitDataError, validate_init_data

app = FastAPI(title="Creator Kristina — Telegram Mini App Bot")


# ----------------------
# Helpers
# ----------------------

def _derive_urls() -> tuple[str | None, str | None]:
    webapp_url = settings.WEBAPP_URL
    webhook_url = settings.WEBHOOK_URL
    if settings.PUBLIC_BASE_URL:
        base = settings.PUBLIC_BASE_URL.rstrip("/")
        if not webapp_url:
            webapp_url = f"{base}/webapp"
        if not webhook_url:
            webhook_url = f"{base}/telegram/webhook"
    return webapp_url, webhook_url


def _generated_dir() -> Path:
    p = Path(settings.GENERATED_DIR)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _public_file_url(path_name: str) -> str:
    # Relative URL served by this backend
    if settings.PUBLIC_BASE_URL:
        return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/generated/{path_name}"
    return f"/generated/{path_name}"


def _ref_link(tg_id: int) -> Optional[str]:
    if not settings.BOT_USERNAME:
        return None
    return f"https://t.me/{settings.BOT_USERNAME}?start=ref_{tg_id}"


def _welcome_text(u) -> str:
    now = int(time.time())
    is_pro = u.sub_until > now
    parts = [
        "<b>Creator Mini App</b> — генерации через Hugging Face (serverless).",
        "\n<b>Как это работает:</b> чат / картинка / видео.",
    ]
    if is_pro:
        parts.append(f"\n⭐ <b>PRO активен</b> до: <code>{time.strftime('%Y-%m-%d %H:%M', time.localtime(u.sub_until))}</code>")
    else:
        parts.append(f"\n🎁 Бесплатно осталось: <b>{u.free_left}</b> | Кредиты: <b>{u.credits}</b>")
        parts.append("\nПосле лимита можно купить PRO (Telegram Stars) или получить кредиты по рефералке.")

    if settings.CHANNEL_URL:
        parts.append(f"\n\n📣 Канал: {settings.CHANNEL_URL}")
    if settings.SUPPORT_URL:
        parts.append(f"\n🧑‍💻 Поддержка: {settings.SUPPORT_URL}")
    return "".join(parts)


def _main_keyboard(user_id: int) -> dict:
    webapp_url, _ = _derive_urls()
    kb: list[list[dict]] = []

    if webapp_url:
        kb.append([{ "text": "🚀 Открыть Mini App", "web_app": {"url": webapp_url} }])

    kb.append([{"text": "⭐ Купить PRO (Stars)", "callback_data": "buy_pro"}])

    ref = _ref_link(user_id)
    if ref:
        kb.append([{"text": "🎁 Пригласи друга = +1 генерация", "url": ref}])

    if settings.CHANNEL_URL:
        kb.append([{"text": "📣 Перейти в канал", "url": settings.CHANNEL_URL}])

    return {"inline_keyboard": kb}


def _parse_start_param(text: str) -> Optional[str]:
    # /start or /start <param>
    parts = text.split(maxsplit=1)
    if len(parts) == 2:
        return parts[1].strip()
    return None


def _ensure_user_from_tg_message(msg: dict) -> Any:
    user = msg.get("from") or {}
    tg_id = int(user.get("id"))
    return upsert_user(
        tg_id=tg_id,
        username=user.get("username"),
        first_name=user.get("first_name"),
        last_name=user.get("last_name"),
    )


def _auth_from_initdata(init_data: str) -> Any:
    user_obj, _ = validate_init_data(init_data, settings.BOT_TOKEN)
    tg_id = int(user_obj["id"])
    return upsert_user(
        tg_id=tg_id,
        username=user_obj.get("username"),
        first_name=user_obj.get("first_name"),
        last_name=user_obj.get("last_name"),
    )


# ----------------------
# Startup
# ----------------------

@app.on_event("startup")
async def _startup():
    init_db()
    _generated_dir()
    webapp_url, webhook_url = _derive_urls()
    if webhook_url:
        await tg_api.set_webhook(webhook_url)


# ----------------------
# Web pages / static
# ----------------------

@app.get("/")
async def root():
    return {"ok": True, "name": "creator-miniapp-bot"}


@app.get("/webapp", response_class=HTMLResponse)
async def webapp_index():
    html_path = Path(__file__).resolve().parent.parent / "webapp" / "index.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/generated/{file_name}")
async def generated_file(file_name: str):
    f = _generated_dir() / file_name
    if not f.exists():
        raise HTTPException(status_code=404, detail="not_found")
    # Let browser infer content type
    return FileResponse(str(f))


# ----------------------
# Mini App API
# ----------------------

class GenerateRequest(BaseModel):
    kind: str = Field(..., pattern=r"^(chat|image|video)$")
    prompt: str = Field(..., min_length=1, max_length=4000)
    initData: Optional[str] = None


def _get_initdata(initData: str | None, header: str | None) -> str:
    init_data = (initData or "").strip() or (header or "").strip()
    if not init_data:
        raise HTTPException(status_code=401, detail="missing_initData")
    return init_data


@app.get("/api/me")
async def api_me(x_tg_initdata: str | None = Header(default=None)):
    try:
        user = _auth_from_initdata(_get_initdata(None, x_tg_initdata))
    except InitDataError:
        raise HTTPException(status_code=401, detail="bad_initData")

    now = int(time.time())
    return {
        "tg_id": user.tg_id,
        "username": user.username,
        "free_left": user.free_left,
        "credits": user.credits,
        "is_pro": user.sub_until > now,
        "sub_until": user.sub_until,
        "channel_url": settings.CHANNEL_URL,
        "support_url": settings.SUPPORT_URL,
    }


@app.post("/api/generate")
async def api_generate(req: GenerateRequest, x_tg_initdata: str | None = Header(default=None)):
    try:
        user = _auth_from_initdata(_get_initdata(req.initData, x_tg_initdata))
    except InitDataError:
        raise HTTPException(status_code=401, detail="bad_initData")

    allowed, reason = consume_generation(user.tg_id)
    if not allowed:
        raise HTTPException(status_code=402, detail={"code": "limit", "message": "Лимит исчерпан. Купи PRO или получи кредиты по рефералке."})

    kind = req.kind
    prompt = req.prompt.strip()

    try:
        if kind == "chat":
            out = generate_chat(prompt)
            log_generation(user.tg_id, kind, prompt, None)
            return {"kind": "chat", "text": out.text or ""}

        if kind == "image":
            out = generate_image(prompt)
            name = f"{user.tg_id}_img_{uuid.uuid4().hex}.{out.file_ext}"
            path = _generated_dir() / name
            path.write_bytes(out.bytes_data or b"")
            log_generation(user.tg_id, kind, prompt, str(path))
            return {"kind": "image", "url": _public_file_url(name)}

        if kind == "video":
            out = generate_video(prompt)
            name = f"{user.tg_id}_vid_{uuid.uuid4().hex}.{out.file_ext}"
            path = _generated_dir() / name
            path.write_bytes(out.bytes_data or b"")
            log_generation(user.tg_id, kind, prompt, str(path))
            return {"kind": "video", "url": _public_file_url(name)}

        raise HTTPException(status_code=400, detail="bad_kind")
    except Exception as e:
        # If generation fails, we don't refund the counter in this simple MVP.
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/buy")
async def api_buy(x_tg_initdata: str | None = Header(default=None)):
    try:
        user = _auth_from_initdata(_get_initdata(None, x_tg_initdata))
    except InitDataError:
        raise HTTPException(status_code=401, detail="bad_initData")

    payload = f"sub_pro:{user.tg_id}:{int(time.time())}"
    prices = [{"label": "PRO 30 дней", "amount": settings.PRO_PRICE_XTR}]

    link = await tg_api.create_invoice_link(
        title=settings.PRO_TITLE,
        description=settings.PRO_DESCRIPTION,
        payload=payload,
        prices=prices,
        currency="XTR",
        provider_token="",
        subscription_period=settings.PRO_SUBSCRIPTION_PERIOD_SECONDS,
    )
    return {"invoiceLink": link}


@app.get("/api/ref")
async def api_ref(x_tg_initdata: str | None = Header(default=None)):
    try:
        user = _auth_from_initdata(_get_initdata(None, x_tg_initdata))
    except InitDataError:
        raise HTTPException(status_code=401, detail="bad_initData")

    ref = _ref_link(user.tg_id)
    return {"refLink": ref}


# ----------------------
# Telegram webhook
# ----------------------

@app.post("/telegram/webhook")
async def telegram_webhook(update: dict):
    # 1) Payments pre-checkout
    if "pre_checkout_query" in update:
        q = update["pre_checkout_query"]
        await tg_api.answer_pre_checkout_query(q["id"], ok=True)
        return {"ok": True}

    # 2) Message / payment success
    msg = update.get("message") or update.get("edited_message")
    if msg:
        # successful payment
        if "successful_payment" in msg:
            sp = msg["successful_payment"]
            user = _ensure_user_from_tg_message(msg)
            payload = sp.get("invoice_payload", "")
            stars = int(sp.get("total_amount", 0))
            charge_id = sp.get("telegram_payment_charge_id", "")
            if charge_id:
                log_payment(user.tg_id, payload, charge_id, stars)
            # Extend subscription
            new_until = set_subscription(user.tg_id, settings.PRO_SUBSCRIPTION_PERIOD_SECONDS)
            await tg_api.send_message(
                user.tg_id,
                f"✅ Оплата получена! PRO активирован до <code>{time.strftime('%Y-%m-%d %H:%M', time.localtime(new_until))}</code>.",
                reply_markup=_main_keyboard(user.tg_id),
            )
            return {"ok": True}

        text = (msg.get("text") or "").strip()
        if text:
            user_id = int(msg["chat"]["id"])

            # Ensure user exists in db
            existing = get_user(user_id)
            user = _ensure_user_from_tg_message(msg)

            # /start
            if text.startswith("/start"):
                param = _parse_start_param(text)
                if param and param.startswith("ref_") and existing is None:
                    try:
                        referrer_id = int(param.replace("ref_", ""))
                        set_referrer(user.tg_id, referrer_id)
                        add_credits(referrer_id, settings.REFERRAL_BONUS_GENERATIONS)
                        # notify referrer (best-effort)
                        await tg_api.send_message(
                            referrer_id,
                            f"🎉 По твоей ссылке пришёл новый пользователь. +{settings.REFERRAL_BONUS_GENERATIONS} генерация(и) на баланс!",
                        )
                    except Exception:
                        pass

                await tg_api.send_message(user_id, _welcome_text(user), reply_markup=_main_keyboard(user_id))
                return {"ok": True}

            # /buy
            if text.startswith("/buy"):
                payload = f"sub_pro:{user.tg_id}:{int(time.time())}"
                prices = [{"label": "PRO 30 дней", "amount": settings.PRO_PRICE_XTR}]
                await tg_api.send_invoice(
                    chat_id=user_id,
                    title=settings.PRO_TITLE,
                    description=settings.PRO_DESCRIPTION,
                    payload=payload,
                    prices=prices,
                    currency="XTR",
                    provider_token="",
                    subscription_period=settings.PRO_SUBSCRIPTION_PERIOD_SECONDS,
                )
                return {"ok": True}

            # /status
            if text.startswith("/status"):
                u = get_user(user_id) or user
                await tg_api.send_message(user_id, _welcome_text(u), reply_markup=_main_keyboard(user_id))
                return {"ok": True}

            # Other text = chat generation
            allowed, _ = consume_generation(user_id)
            if not allowed:
                await tg_api.send_message(
                    user_id,
                    "Лимит исчерпан. Открой Mini App и купи PRO или получи кредиты по рефералке.",
                    reply_markup=_main_keyboard(user_id),
                )
                return {"ok": True}

            try:
                out = generate_chat(text)
                log_generation(user_id, "chat", text, None)
                await tg_api.send_message(user_id, out.text or "")
            except Exception as e:
                await tg_api.send_message(user_id, f"Ошибка генерации: {e}")

    # 3) Callback queries (buttons)
    if "callback_query" in update:
        cq = update["callback_query"]
        data = cq.get("data")
        from_user = cq.get("from") or {}
        user_id = int(from_user.get("id"))
        upsert_user(user_id, from_user.get("username"), from_user.get("first_name"), from_user.get("last_name"))

        if data == "buy_pro":
            payload = f"sub_pro:{user_id}:{int(time.time())}"
            prices = [{"label": "PRO 30 дней", "amount": settings.PRO_PRICE_XTR}]
            await tg_api.send_invoice(
                chat_id=user_id,
                title=settings.PRO_TITLE,
                description=settings.PRO_DESCRIPTION,
                payload=payload,
                prices=prices,
                currency="XTR",
                provider_token="",
                subscription_period=settings.PRO_SUBSCRIPTION_PERIOD_SECONDS,
            )
            await tg_api.send_message(user_id, "Ок, отправила счёт ⭐")
        return {"ok": True}

    return {"ok": True}

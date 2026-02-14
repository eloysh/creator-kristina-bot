from __future__ import annotations

import httpx

from .config import settings


class TelegramAPI:
    def __init__(self):
        self.base_url = f"https://api.telegram.org/bot{settings.BOT_TOKEN}"

    async def _post(self, method: str, data: dict | None = None, files: dict | None = None) -> dict:
        url = f"{self.base_url}/{method}"
        async with httpx.AsyncClient(timeout=30) as client:
            if files:
                r = await client.post(url, data=data or {}, files=files)
            else:
                r = await client.post(url, json=data or {})
            r.raise_for_status()
            payload = r.json()
            if not payload.get("ok"):
                raise RuntimeError(payload)
            return payload

    async def set_webhook(self, url: str) -> None:
        await self._post("setWebhook", {"url": url})

    async def send_message(self, chat_id: int, text: str, reply_markup: dict | None = None, disable_web_page_preview: bool = True):
        data = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": disable_web_page_preview,
        }
        if reply_markup:
            data["reply_markup"] = reply_markup
        await self._post("sendMessage", data)

    async def send_photo(self, chat_id: int, photo_bytes: bytes, caption: str | None = None):
        data = {"chat_id": str(chat_id)}
        if caption:
            data["caption"] = caption
        files = {"photo": ("image.png", photo_bytes)}
        await self._post("sendPhoto", data=data, files=files)

    async def send_video(self, chat_id: int, video_bytes: bytes, caption: str | None = None):
        data = {"chat_id": str(chat_id)}
        if caption:
            data["caption"] = caption
        files = {"video": ("video.mp4", video_bytes)}
        await self._post("sendVideo", data=data, files=files)

    async def answer_pre_checkout_query(self, pre_checkout_query_id: str, ok: bool, error_message: str | None = None):
        data: dict = {"pre_checkout_query_id": pre_checkout_query_id, "ok": ok}
        if not ok and error_message:
            data["error_message"] = error_message
        await self._post("answerPreCheckoutQuery", data)

    async def send_invoice(
        self,
        chat_id: int,
        title: str,
        description: str,
        payload: str,
        prices: list[dict],
        currency: str = "XTR",
        provider_token: str = "",
        subscription_period: int | None = None,
        start_parameter: str | None = None,
    ):
        data: dict = {
            "chat_id": chat_id,
            "title": title,
            "description": description,
            "payload": payload,
            "provider_token": provider_token,
            "currency": currency,
            "prices": prices,
        }
        if subscription_period is not None:
            data["subscription_period"] = subscription_period
        if start_parameter:
            data["start_parameter"] = start_parameter
        await self._post("sendInvoice", data)

    async def create_invoice_link(
        self,
        title: str,
        description: str,
        payload: str,
        prices: list[dict],
        currency: str = "XTR",
        provider_token: str = "",
        subscription_period: int | None = None,
    ) -> str:
        data: dict = {
            "title": title,
            "description": description,
            "payload": payload,
            "provider_token": provider_token,
            "currency": currency,
            "prices": prices,
        }
        if subscription_period is not None:
            data["subscription_period"] = subscription_period
        res = await self._post("createInvoiceLink", data)
        return res["result"]


tg_api = TelegramAPI()

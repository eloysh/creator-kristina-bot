from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App configuration via environment variables."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # -----------------
    # Telegram
    # -----------------
    BOT_TOKEN: str

    # Public HTTPS URL of your deployed backend, e.g. https://your-service.onrender.com
    PUBLIC_BASE_URL: str | None = None

    # Webhook URL for Telegram updates. If not set but PUBLIC_BASE_URL is set,
    # we will derive it as: {PUBLIC_BASE_URL}/telegram/webhook
    WEBHOOK_URL: str | None = None

    # Mini App URL. If not set but PUBLIC_BASE_URL is set,
    # we will derive it as: {PUBLIC_BASE_URL}/webapp
    WEBAPP_URL: str | None = None

    # Your public channel link (optional). Displayed in UI.
    CHANNEL_URL: str | None = None

    # Your support/contact link (optional) — e.g. https://t.me/username
    SUPPORT_URL: str | None = None

    # Bot username without @, used for referral deep links
    BOT_USERNAME: str | None = None

    # -----------------
    # Hugging Face Inference Providers
    # -----------------
    HF_TOKEN: str

    # provider: "auto" (default) or specific provider name
    HF_PROVIDER: str = "auto"

    # Model ids on the Hub (can be changed any time)
    HF_CHAT_MODEL: str = "meta-llama/Meta-Llama-3-8B-Instruct"
    HF_IMAGE_MODEL: str = "black-forest-labs/FLUX.1-schnell"
    HF_VIDEO_MODEL: str = "Wan-AI/Wan2.1-T2V-14B"

    # Timeouts (seconds)
    HF_TIMEOUT: int = 120

    # -----------------
    # Monetization / Limits
    # -----------------
    FREE_GENERATIONS_PER_USER: int = 2
    REFERRAL_BONUS_GENERATIONS: int = 1

    # Telegram Stars subscription
    PRO_TITLE: str = "Creator PRO"
    PRO_DESCRIPTION: str = "Безлимит генераций на 30 дней (чат/картинка/видео)"
    PRO_PRICE_XTR: int = 399  # stars
    PRO_SUBSCRIPTION_PERIOD_SECONDS: int = 2592000  # 30 days (Telegram requirement)

    # -----------------
    # Storage
    # -----------------
    GENERATED_DIR: str = "/tmp/generated"

    # SQLite path by default; you can mount persistent disk on Render, or point to a volume.
    DB_PATH: str = "./data.db"


settings = Settings()

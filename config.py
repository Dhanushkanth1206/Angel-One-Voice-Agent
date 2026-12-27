import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # LiveKit
    livekit_url: str
    livekit_api_key: str
    livekit_api_secret: str

    # LLM
    groq_api_key: str
    groq_model: str = "openai/gpt-oss-20b"

    # Angel One SmartAPI
    angel_api_key: str
    angel_client_code: str
    angel_pin: str
    angel_totp_secret: str

    # Trading safety rails
    dry_run: bool = True
    default_product_type: str = "DELIVERY"  # DELIVERY (CNC) or INTRADAY (MIS)
    max_order_qty: int = 10
    max_order_value_inr: float = 25000.0


settings = Settings()

os.environ.setdefault("LIVEKIT_URL", settings.livekit_url)
os.environ.setdefault("LIVEKIT_API_KEY", settings.livekit_api_key)
os.environ.setdefault("LIVEKIT_API_SECRET", settings.livekit_api_secret)
os.environ.setdefault("GROQ_API_KEY", settings.groq_api_key)

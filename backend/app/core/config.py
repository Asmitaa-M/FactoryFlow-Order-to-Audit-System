"""Application settings, read from environment variables (see .env.example)."""
from decimal import Decimal
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    jwt_secret: str = Field(min_length=32)  # no default: the app must not start without a secret
    jwt_expire_minutes: int = 480
    cookie_secure: bool = False  # set True when served over HTTPS

    variance_tolerance_pct: Decimal = Decimal("3")
    gst_rate_pct: Decimal = Decimal("5")

    factory_name: str = "FactoryFlow Foods (Demo)"
    factory_address: str = "12 Industrial Estate, Thuvakudi, Tiruchirappalli, Tamil Nadu 620015"
    factory_gstin: str = "33DUMMY0000F1Z5"  # deliberately fictional
    factory_state: str = "Tamil Nadu"
    factory_state_code: str = "33"


@lru_cache
def get_settings() -> Settings:
    return Settings()

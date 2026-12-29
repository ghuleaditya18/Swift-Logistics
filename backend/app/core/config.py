from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    POSTGRES_DB: str
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432

    SECRET_KEY: str = Field(min_length=32)

    JWT_ALGORITHM: Literal["HS256"] = "HS256"

    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=30,
        gt=0,
    )

    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(
        default=7,
        gt=0,
    )

    MAX_LOGIN_ATTEMPTS: int = Field(
        default=5,
        gt=0,
    )

    LOCKOUT_MINUTES: int = Field(
        default=15,
        gt=0,
    )

    DISTANCE_PROVIDER: str = "haversine"
    MAPS_PROVIDER_BASE_URL: str | None = None
    MAPS_PROVIDER_API_KEY: str | None = None
    MAPS_PROVIDER_TIMEOUT_SECONDS: float = Field(
        default=5.0,
        gt=0,
    )

    GEOCODING_PROVIDER: str | None = None
    GEOCODING_BASE_URL: str | None = None
    GEOCODING_API_KEY: str | None = None

    GEOAPIFY_API_KEY: str | None = None
    GEOAPIFY_ROUTING_MODE: str = "drive"
    GEOAPIFY_TRAFFIC_MODEL: Literal["free_flow", "approximated"] = "approximated"
    PROOF_UPLOAD_DIR: str = "uploads/proofs"

    # Notification & background worker settings
    NOTIFICATION_PROVIDER: str = "fake"
    NOTIFICATION_MAX_RETRIES: int = 3
    NOTIFICATION_RETRY_DELAY_SECONDS: int = 60
    WORKER_NOTIFICATION_POLL_SECONDS: int = 30
    WORKER_DISPATCH_BATCH_SIZE: int = 25
    WORKER_STALE_TRANSIT_BATCH_SIZE: int = 50
    WORKER_RETRY_BATCH_SIZE: int = 50
    WORKER_INVOICE_REMINDER_BATCH_SIZE: int = 50
    WORKER_NOTIFICATION_BATCH_SIZE: int = 50
    WORKER_LOCATION_CLEANUP_BATCH_SIZE: int = 1000
    WORKER_HEARTBEAT_FILE: str = "/tmp/swift_worker_heartbeat"

    # Live tracking, WebSocket & public tracking settings
    LOCATION_RETENTION_DAYS: int = Field(default=90, gt=0)
    LOCATION_DEDUPE_SECONDS: int = Field(default=2, ge=0)
    LOCATION_STALE_SECONDS: int = Field(default=120, gt=0)
    PUBLIC_TRACKING_EXPIRY_DAYS: int = Field(default=7, gt=0)
    PUBLIC_TRACKING_RATE_LIMIT_PER_MINUTE: int = Field(default=30, gt=0)
    WS_AUTH_TIMEOUT_SECONDS: float = Field(default=5.0, gt=0, le=5.0)
    ETA_AVERAGE_SPEED_KMH: float = Field(default=30.0, gt=0)

    @field_validator("GEOAPIFY_TRAFFIC_MODEL", mode="before")
    @classmethod
    def normalize_traffic_model(cls, value):
        if value is None:
            return "approximated"
        if isinstance(value, str):
            cleaned = value.strip().lower()
            return cleaned or "approximated"
        return value

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            database=self.POSTGRES_DB,
        )


settings = Settings()
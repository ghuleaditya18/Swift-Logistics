from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    DATABASE_URL: str

    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env"
    )
    MAX_LOGIN_ATTEMPTS: int = 5
    ACCOUNT_LOCKOUT_MINUTES: int = 15
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    IMPORT_STORAGE_DIR: str = str(BASE_DIR / "storage" / "imports")
    MAX_IMPORT_ROWS: int = 10_000

    # AI Integration (OpenAI-compatible / LM Studio / mock / disabled)
    AI_PROVIDER: str = "mock"
    AI_BASE_URL: str = "http://localhost:1234/v1"
    AI_API_KEY: str = ""
    AI_MODEL: str = ""
    AI_TIMEOUT_SECONDS: int = 30
    AI_DAILY_TOKEN_LIMIT: int = 100_000
    AI_RATE_LIMIT_PER_MINUTE: int = 20


settings = Settings()
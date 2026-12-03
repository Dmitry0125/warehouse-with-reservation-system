# чтение настроек из .env

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DB_HOST: str
    DB_PORT: int
    DB_USER: str
    DB_PASS: str
    DB_NAME: str

    # 10 секунд по умолчанию удобно для демонстрации работы воркера.
    RESERVATION_SECONDS: int = Field(default=10, gt=0, le=86_400)

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()
